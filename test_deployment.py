import tempfile
import unittest

from live import URL, server
from smoke import check


class Deployment(unittest.TestCase):
    def test_rehearsal(self):
        with tempfile.TemporaryDirectory() as tmp:
            for phase in ("seed", "resume"):
                with server(tmp):
                    self.assertEqual(len(check(URL, phase, False)), 5)

    def test_pg_schema(self):
        from pgstore import SCHEMA

        self.assertEqual(SCHEMA.count("CREATE TABLE"), 4)
        from unittest.mock import patch
        import storage

        with (
            patch.object(storage, "POSTGRES", None),
            patch.dict("os.environ", RENDER="true"),
        ):
            with self.assertRaises(RuntimeError):
                storage.init()

    def test_https(self):
        with self.assertRaises(ValueError):
            check("http://example.invalid")
