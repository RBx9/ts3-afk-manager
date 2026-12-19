import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import manager as m
import settings


class TestManager(unittest.TestCase):
    def setUp(self):
        self.stop = Mock()
        self.stop.is_set.return_value = self.stop.wait.return_value = False
        self.client = dict(client_type="0", clid="4", cid="3", client_nickname="Guest",
                           client_idle_time="900000", client_servergroups="5",
                           client_unique_identifier="one")
        self.q, self.emit = Mock(), Mock()
        self.policy = m.Policy()

    def scan(self, **options):
        rules = m.Rules.read(settings.DEFAULT | {"preview": False} | options)
        self.policy.scan([self.client], rules, self.q, self.emit, self.stop)

    def test_preview(self):
        self.scan(preview=True)
        self.q.send.assert_not_called()
        self.emit.assert_called_with("rows", [("Guest", 3, 900, "Would move")])

    def test_preview_interrupts_live_batch(self):
        rules = m.Rules.read(settings.DEFAULT | {"preview": False})
        self.policy.scan([self.client], rules, self.q, self.emit, self.stop,
                         lambda: m.Rules.read(settings.DEFAULT))
        self.q.send.assert_not_called()

    def test_skip(self):
        self.scan(ignored="3,4")
        self.scan(exempt="5")
        for attr, value in [("cid", "9"), ("client_type", "1"), ("client_servergroups", "")]:
            with patch.dict(self.client, {attr: value}):
                self.scan()
        self.q.send.assert_not_called()

    def test_return_only_own_move(self):
        self.scan(restore=True)
        self.q.send.assert_any_call("clientmove", clid=4, cid=9)
        self.client.update(cid="9", client_idle_time="0")
        self.scan(restore=True)
        self.scan(restore=True)
        self.assertEqual(self.q.send.call_count, 3)
        self.q.send.assert_called_with("clientmove", clid=4, cid=3)

    def test_reused_client_id(self):
        self.scan(restore=True, poke=False)
        self.client.update(cid="9", client_idle_time="0", client_unique_identifier="two")
        self.scan(restore=True)
        self.assertEqual(self.q.send.call_count, 1)

    def test_rejection_no_poke_or_success(self):
        self.q.send.side_effect = m.Rejected("denied")
        self.scan()
        self.scan()
        self.assertEqual(self.q.send.call_count, 1)
        self.assertFalse(any(c.args[0] == "move" for c in self.emit.call_args_list))

    def test_warn_once(self):
        self.client.update(client_idle_time="891000")
        self.scan(warning="15")
        self.scan(warning="15")
        self.q.send.assert_called_once_with("clientpoke", clid=4, msg="AFK move in 9s")

    def test_invalid(self):
        for cfg in [{"cid": "0"}, {"time": "-5"}, {"warning": "900"}, {"exempt": "1,abc"}]:
            with self.assertRaises(ValueError):
                m.Rules.read(settings.DEFAULT | cfg)

    def test_parser(self):
        q = m.Query.__new__(m.Query)
        q.sock = Mock()
        q.stream = io.BytesIO(b"clid=2 name=A\\sB|clid=4 name=X\\pY\n\rerror id=0 msg=ok\n\rerror id=2568 msg=denied\n\r")
        self.assertEqual(q.send("clientlist")[1]["name"], "X|Y")
        with self.assertRaises(m.Rejected):
            q.send("use", sid=1)
        with self.assertRaises(ConnectionError):
            q.send("clientlist")
        s = "\\ /|\n\r\t"
        self.assertEqual(m.decode(m.escape(s)), s)
        self.assertNotIn("\n", m.escape(s))

    @patch("manager.Query")
    def test_reconnect(self, query):
        query.side_effect = [OSError("lost"), m.Rejected("login denied")]
        m.run(settings.DEFAULT, Mock(), self.emit, self.stop)
        self.stop.wait.assert_called_once_with(3)
        self.assertEqual(query.call_count, 2)
        self.emit.assert_called_with("status", "Offline")

    @patch("settings.protect", return_value="cipher")
    def test_migrate(self, protect):
        with tempfile.TemporaryDirectory() as d:
            old = Path(d) / "old.json"
            old.write_text(json.dumps({"pass": "sample", "cid": "57", "auto_connect": True}))
            data = settings.legacy(old)
            dest = Path(d) / "profiles.json"
            settings.write(data, dest)
            cfg = settings.DEFAULT | settings.read(dest)["profiles"]["Default"]
            self.assertEqual(cfg["cid"], "57")
            self.assertTrue(cfg["preview"])
            self.assertFalse(cfg["auto_connect"])
            self.assertNotIn("sample", dest.read_text())


if __name__ == "__main__":
    unittest.main()
