import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import timedelta
from pathlib import Path

import storage
from composer import REFERENCE, compose
from conversation import classify
from dataset import load
from engine import eligible
from evaluation import evaluate
from live import call, latency, server
from models import Push
from policy import active, consent

data = load()
triggers = list(data["trigger"].values())
now = REFERENCE.isoformat()


def push(scope, p, v=1, status=200):
    key = {
        "merchant": "merchant_id",
        "customer": "customer_id",
        "category": "slug",
        "trigger": "id",
    }[scope]
    return call(
        "context",
        dict(scope=scope, payload=p, version=v, context_id=p[key], delivered_at=now),
        status,
    )


def tick(ids, at=now):
    return call("tick", dict(now=at, available_triggers=ids))["actions"]


def reply(a, msg, n=2):
    return call(
        "reply",
        dict(
            conversation_id=a["conversation_id"],
            merchant_id=a["merchant_id"],
            from_role="customer" if a.get("customer_id") else "merchant",
            customer_id=a.get("customer_id"),
            message=msg,
            turn_number=n,
            received_at=now,
        ),
    )


class Units(unittest.TestCase):
    def setUp(self):
        self.t = triggers[2]
        self.c = data["customer"][self.t["customer_id"]]
        self.m = data["merchant"][self.t["merchant_id"]]
        self.cat = data["category"]["dentists"]

    def test_versions(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.addCleanup(setattr, storage, "POSTGRES", storage.POSTGRES)
            storage.POSTGRES = None
            old = storage.DB
            self.addCleanup(setattr, storage, "DB", old)
            storage.DB = Path(tmp) / "test.db"
            storage.init()

            def write(v):
                with storage.transaction() as db:
                    return storage.put(
                        db,
                        Push(
                            scope="category",
                            context_id="dentists",
                            version=v,
                            payload=dict(slug="dentists", v=v),
                            delivered_at=now,
                        ),
                    )

            with ThreadPoolExecutor(10) as pool:
                list(pool.map(write, range(20)))
            self.assertFalse(write(10)["accepted"])
            with storage.transaction(False) as db:
                self.assertEqual(storage.get(db, "category", "dentists")["v"], 19)

    def test_relationship(self):
        self.assertTrue(eligible(self.cat, self.m, self.t, self.c, REFERENCE))
        self.assertFalse(
            eligible(data["category"]["salons"], self.m, self.t, self.c, REFERENCE)
        )
        self.assertFalse(consent(self.c | dict(merchant_id="other"), self.t, REFERENCE))

    def test_consent(self):
        for patch in [
            dict(consent={}),
            dict(state="churned"),
            dict(preferences=dict(channel="sms")),
            dict(consent=self.c["consent"] | dict(scope=["promotional_offers"])),
        ]:
            self.assertFalse(consent(self.c | patch, self.t, REFERENCE))

    def test_expiry(self):
        self.assertFalse(
            eligible(self.cat, self.m, self.t, self.c, REFERENCE.replace(year=2027))
        )
        self.assertNotIn("Deep Cleaning @ ₹499", active(self.m, REFERENCE))

    def test_validator(self):
        a = compose(self.cat, self.m, self.t, self.c)

        def issues(x, history=()):
            return evaluate(x, self.cat, self.m, self.t, self.c, REFERENCE, history)[1]

        self.assertFalse(issues(a))
        self.assertIn("weak CTA", issues(a | dict(cta="bad")))
        self.assertIn("repeat", issues(a, [a["body"]]))
        bad = issues(
            a | dict(body=a["body"] + " guaranteed ₹98765432 Deep Cleaning @ ₹499")
        )
        self.assertTrue(
            {"taboo vocabulary", "invalid offer", "unsupported number"} <= set(bad)
        )

    def test_intents(self):
        for intent, examples in dict(
            auto=[
                "Thank you for contacting us",
                "Your message has been received",
                "We will get back to you shortly",
                "Our team will contact you",
            ],
            accept=["Yes, start", "Go ahead", "Please proceed", "Okay, let's do it"],
            later=["busy"],
            decline=["not interested"],
            hostile=["idiot"],
            redirect=["File GST?"],
        ).items():
            for s in examples:
                self.assertEqual(classify(s), intent, s)

    def test_categories(self):
        seen = set()
        for t in triggers[:25]:
            m = data["merchant"][t["merchant_id"]]
            c = data["customer"].get(t.get("customer_id"))
            cat = data["category"][m["category_slug"]]
            seen.add(cat["slug"])
            a = compose(cat, m, t, c)
            self.assertEqual(a, compose(cat, m, t, c))
            self.assertFalse(evaluate(a, cat, m, t, c, REFERENCE)[1])
        self.assertEqual(len(seen), 5)


class HTTP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.s = server(cls.folder.name)
        cls.s.__enter__()
        cls.addClassCleanup(lambda: cls.s.__exit__(None, None, None))

    def setUp(self):
        call("teardown", {})
        self.assertEqual(sum(call("healthz")["contexts_loaded"].values()), 0)

    def seed(self, index=0):
        t = triggers[index]
        m = data["merchant"][t["merchant_id"]]
        push("category", data["category"][m["category_slug"]])
        push("merchant", m)
        if t.get("customer_id"):
            push("customer", data["customer"][t["customer_id"]])
        push("trigger", t)
        return tick([t["id"]])[0]

    def test_contract(self):
        self.assertIn("model", call("metadata"))
        for path in ["context", "tick", "reply"]:
            call(path, {}, 400)
        self.assertEqual(tick([]), [])
        t = triggers[0]
        self.assertEqual(push("trigger", t), push("trigger", t))
        self.assertEqual(tick([t["id"], "unknown"]), [])
        push("trigger", t, 2)
        self.assertEqual(push("trigger", t, 1, 409)["current_version"], 2)

    def test_injected_customer(self):
        a = self.seed()
        c = deepcopy(data["customer"][triggers[2]["customer_id"]])
        c["customer_id"] = "new-client"
        c["identity"]["name"] = "Test client"
        push("customer", c)
        t = triggers[2] | dict(id="new-recall", customer_id="new-client")
        push("trigger", t)
        result = tick(["new-recall"])[0]
        self.assertIn("Test client", result["body"])
        self.assertEqual(result["merchant_id"], a["merchant_id"])
        self.assertEqual(reply(result, "STOP")["action"], "end")

    def test_priority_and_expiry(self):
        a = self.seed()
        for n in range(24):
            push(
                "trigger",
                triggers[0]
                | dict(
                    id=f"local{n}",
                    kind="local_news",
                    payload=dict(headline=f"Notice {n}"),
                    urgency=5 if n == 23 else 1,
                    suppression_key=f"n{n}",
                ),
            )
        ids = [f"local{n}" for n in range(24)]
        self.assertEqual(tick(ids)[0]["trigger_id"], "local23")
        self.assertEqual(len(tick(ids)), 4)
        push("trigger", triggers[0] | dict(expires_at=now), 2)
        self.assertEqual(reply(a, "yes")["action"], "end")

    def test_restart(self):
        a = self.seed()
        self.__class__.s.__exit__(None, None, None)
        self.__class__.s = server(self.folder.name)
        self.__class__.s.__enter__()
        self.assertEqual(tick([a["trigger_id"]]), [])
        self.assertIn("JIDA", reply(a, "Please proceed")["body"])

    def test_adapt(self):
        a = self.seed()
        t = triggers[0]
        m = deepcopy(data["merchant"][a["merchant_id"]])
        cat = deepcopy(data["category"]["dentists"])
        cat["digest"].append(
            dict(
                id="new", kind="research", title="Injected study", source="Test journal"
            )
        )
        push("category", cat, 2)
        m["customer_aggregate"] = {}
        m["signals"] = []
        m["performance"]["views"] = 98345
        push("merchant", m, 2)
        for key, sup in [("one", t["suppression_key"]), ("two", "fresh")]:
            push(
                "trigger",
                t | dict(id=key, suppression_key=sup, payload=dict(top_item_id="new")),
            )
        actions = tick(["one", "two"])
        self.assertEqual(len(actions), 1)
        self.assertEqual(actions[0]["trigger_id"], "two")
        for phrase in ["98345", "Test journal", "Injected study"]:
            self.assertIn(phrase, actions[0]["body"])

    def test_customer(self):
        a = self.seed(2)
        self.assertEqual(a["send_as"], "merchant_on_behalf")
        self.assertEqual(reply(a, "YES")["action"], "send")
        c = data["customer"][a["customer_id"]]
        push("customer", c | dict(consent={}), 2)
        self.assertEqual(reply(a, "details", 3)["action"], "end")
        push("trigger", triggers[2] | dict(id="again", suppression_key="again"))
        self.assertFalse(tick(["again"]))

    def test_auto(self):
        a = self.seed()
        for n in range(2, 6):
            self.assertEqual(
                reply(a, "Thank you for contacting us", n)["action"], "end"
            )

    def test_commit(self):
        a = self.seed(12)
        responses = [
            reply(a, s, n)
            for n, s in enumerate(
                ["How does it work?", "How much?", "Ok lets do it. Whats next?"], 2
            )
        ]
        self.assertEqual(len({r["body"] for r in responses}), 3)
        self.assertIn("thali", responses[-1]["body"])
        self.assertEqual(reply(a, "go ahead", 5)["action"], "end")

    def test_hostile(self):
        a = self.seed()
        self.assertIn("sorry", reply(a, "useless spam")["body"])
        self.assertIn("outside", reply(a, "Help file GST?", 3)["body"])
        self.assertEqual(reply(a, "Stop messaging me", 4)["action"], "end")
        push("trigger", triggers[1])
        self.assertFalse(tick([triggers[1]["id"]]))

    def test_wait_and_no(self):
        a = self.seed()
        self.assertEqual(reply(a, "busy for 10 minutes")["wait_seconds"], 600)
        self.assertEqual(reply(a, "no", 3)["action"], "end")

    def test_window(self):
        for scope, items in data.items():
            with ThreadPoolExecutor(6) as pool:
                list(pool.map(lambda p: push(scope, p), items.values()))
        self.assertEqual(
            call("healthz")["contexts_loaded"], {s: len(g) for s, g in data.items()}
        )
        ids = list(data["trigger"])
        self.assertFalse(tick(ids, "2028-01-01T00:00:00Z"))
        with ThreadPoolExecutor(3) as pool:
            batches = list(pool.map(tick, [ids] * 3))
        for i in range(1, 13):
            batches.append(
                tick(ids, (REFERENCE + timedelta(minutes=5 * i)).isoformat())
            )
        self.assertEqual(max(map(len, batches)), 20)
        actions = sum(batches, [])
        self.assertEqual(len(actions), len({a["trigger_id"] for a in actions}))
        self.assertEqual(
            {data["merchant"][a["merchant_id"]]["category_slug"] for a in actions},
            set(data["category"]),
        )
        for a in actions:
            self.assertEqual(
                set(a),
                set(
                    "conversation_id merchant_id customer_id send_as trigger_id template_name template_params body cta suppression_key rationale".split()
                ),
            )
            self.assertTrue(a["body"].strip())
        print(
            "Unique sends",
            len(actions),
            "peak ms",
            {k: round(max(v) * 1000, 1) for k, v in latency.items()},
        )
