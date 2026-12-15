import json
import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import bot
import llm
import storage
from composer import REFERENCE, compose
from live import URL, call, server
from models import Push, Tick
from policy import consent
from test_vera import data, now, push, reply, tick, triggers


class Safety(unittest.TestCase):
    def setUp(self):
        self.t = triggers[2]
        self.m = data["merchant"][self.t["merchant_id"]]
        self.c = data["customer"][self.t["customer_id"]]
        self.cat = data["category"]["dentists"]
        self.a = compose(self.cat, self.m, self.t, self.c)
        self.job = (self.a, self.cat, self.m, self.t, self.c, REFERENCE)

    def test_revoked(self):
        for change in (
            {"status": "revoked"},
            {"revoked": True},
            {"opted_out": True},
            {"revoked_at": now},
            {"expires_at": now},
        ):
            self.assertFalse(
                consent(
                    self.c | dict(consent=self.c["consent"] | change), self.t, REFERENCE
                )
            )

    def test_unsupported_language(self):
        self.assertFalse(
            consent(
                self.c | dict(identity=dict(language_pref="unsupported")),
                self.t,
                REFERENCE,
            )
        )

    def test_redaction(self):
        text = json.dumps(llm.options(*self.job)[0])
        for value in [
            self.c["identity"]["name"],
            self.c["customer_id"],
            self.m["merchant_id"],
            "phone_redacted",
            "last_visit",
            "2026-11",
            "Meera",
        ]:
            self.assertNotIn(value, text)

    def test_model_rejection(self):
        for value in [
            None,
            {"body": "Booked today at 90% off"},
            dict(body="[event] YES / STOP", send_as="vera", cta="none"),
        ]:
            provider = Mock()
            provider.complete.return_value = value
            self.assertEqual(llm.edit(provider, self.job, time.monotonic() + 3), self.a)

    def test_timeout_logging(self):
        provider = Mock()
        provider.complete.side_effect = TimeoutError("SECRET_SENTINEL")
        with (
            self.assertLogs(llm.LOG, level="WARNING") as logs,
            patch.dict(os.environ, VERA_LLM_RETRIES="99"),
        ):
            self.assertEqual(llm.edit(provider, self.job, time.monotonic() + 3), self.a)
        self.assertEqual(provider.complete.call_count, 2)
        self.assertNotIn("SECRET_SENTINEL", str(logs.output))

    def test_deadline(self):
        provider = Mock()
        provider.complete.side_effect = lambda *args: time.sleep(1)
        with patch.dict(os.environ, VERA_LLM_BUDGET="0.2"):
            start = time.monotonic()
            self.assertEqual(llm.batch(provider, {"job": self.job}), {})
            self.assertLess(time.monotonic() - start, 0.8)

    def test_no_key(self):
        with patch.dict(os.environ, VERA_LLM_PROVIDER="groq", VERA_LLM_API_KEY=""):
            self.assertIsNone(llm.configured())

    def test_editor_and_consent_race(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(storage, "DB", Path(tmp) / "isolated.db"),
            patch.object(storage, "POSTGRES", None),
        ):
            storage.init()

            def store(scope, key, p, v=1):
                with storage.transaction() as db:
                    storage.put(
                        db,
                        Push(
                            scope=scope,
                            context_id=key,
                            payload=p,
                            version=v,
                            delivered_at=REFERENCE,
                        ),
                    )

            store("category", "dentists", self.cat)
            store("merchant", self.m["merchant_id"], self.m)
            store("customer", self.c["customer_id"], self.c)
            store("trigger", self.t["id"], self.t)
            request = Tick(now=REFERENCE, available_triggers=[self.t["id"]])
            provider = Mock()

            def pick(messages, timeout):
                return json.loads(messages[-1]["content"])["valid_outputs"][-1]

            def revoke(messages, timeout):
                store("customer", self.c["customer_id"], self.c | dict(consent={}), 2)
                return pick(messages, timeout)

            with patch.object(llm, "configured", return_value=provider):
                provider.complete.side_effect = revoke
                self.assertFalse(bot.proactive(request)["actions"])
                store("customer", self.c["customer_id"], self.c, 3)
                provider.complete.side_effect = pick
                result = bot.proactive(request)["actions"][0]
                self.assertIn("Reply YES", result["body"])
                self.assertEqual(result["send_as"], "merchant_on_behalf")
                self.assertFalse(bot.proactive(request)["actions"])


class Boundary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.service = server(cls.folder.name)
        cls.service.__enter__()
        cls.addClassCleanup(lambda: cls.service.__exit__(None, None, None))

    def setUp(self):
        call("teardown", {})

    def raw(self, b, code, mime="application/json"):
        with self.assertRaises(HTTPError) as error:
            urlopen(
                Request(URL + "/v1/context", b, headers={"Content-Type": mime}),
                timeout=10,
            )
        self.addCleanup(error.exception.close)
        self.assertEqual(error.exception.code, code)
        self.assertNotIn("SENSITIVE", error.exception.read().decode())

    def test_invalid_json(self):
        self.raw(b'{"SENSITIVE":', 400)

    def test_size(self):
        self.raw(b" " * 512001, 413)

    def test_type(self):
        self.raw(b"{}", 415, "text/plain")

    def test_ids(self):
        for key in (" ", "x\x00", "x" * 257, "two words"):
            push("category", dict(slug=key), 1, 400)
        push("category", dict(slug="dentists"), 2**70, 400)
        push("trigger", triggers[0] | dict(payload=[]), 1, 400)
        push("trigger", triggers[0] | dict(id=" "), 1, 400)

    def test_bound_sql(self):
        key = "a');DROP/**/TABLE/**/contexts;--"
        push("category", dict(slug=key))
        self.assertEqual(call("healthz")["contexts_loaded"]["category"], 1)
        self.assertFalse(tick([key]))

    def test_missing_recipient(self):
        t = triggers[2]
        push("category", data["category"]["dentists"])
        push("merchant", data["merchant"][t["merchant_id"]])
        push("trigger", t)
        self.assertFalse(tick([t["id"]]))
        push(
            "customer",
            data["customer"][t["customer_id"]] | dict(merchant_id="elsewhere"),
        )
        self.assertFalse(tick([t["id"]]))

    def test_lock(self):
        db = sqlite3.connect(Path(self.folder.name) / "test.db")
        try:
            db.execute("BEGIN IMMEDIATE")
            self.assertEqual(call("healthz")["status"], "ok")
            self.assertEqual(
                call("tick", dict(now=now, available_triggers=[]), 503),
                {"reason": "storage_unavailable"},
            )
        finally:
            db.close()
        self.assertFalse(tick([]))

    def test_repeat_and_end(self):
        t = triggers[0]
        push("category", data["category"]["dentists"])
        push("merchant", data["merchant"][t["merchant_id"]])
        push("trigger", t)
        a = tick([t["id"]] * 3)[0]
        self.assertEqual(reply(a, "tell me more")["action"], "send")
        self.assertEqual(reply(a, "tell me more", 3)["action"], "end")
        self.assertEqual(reply(a, "yes", 4)["action"], "end")

    def test_metadata(self):
        meta = call("metadata")
        self.assertEqual(
            set(meta),
            set(
                "team_name team_members contact_email model approach submitted_at version".split()
            ),
        )
        self.assertNotIn("VERA_LLM_API_KEY", str(meta))

    def test_unexpected_content(self):
        t = triggers[0]
        push("merchant", data["merchant"][t["merchant_id"]])
        push(
            "category",
            dict(
                slug="dentists",
                digest=[dict(id=t["payload"]["top_item_id"], title=None)],
            ),
        )
        push("trigger", t)
        self.assertFalse(tick([t["id"]]))
