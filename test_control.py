import secrets
from pathlib import Path
import tempfile
import unittest
from control import Controller, listen, remote


class TestControl(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.control = Controller(self.root)

    def test_reject_malformed(self):
        for command in ("kick 5", "ban 127.0.0.1\\nstop", "exec whoami", "kick 0",
                        "stop 2", "unban ::1", "ban", "kick 2\nstop"):
            with self.assertRaises(ValueError):
                self.control.command(command)
        self.assertEqual(self.control.command("bans"), [])

    def test_persist(self):
        self.control.command("ban 192.0.2.10")
        reload = Controller(self.root)
        self.assertEqual(reload.command("bans"), ["192.0.2.10"])
        reload.command("unban 192.0.2.10")
        self.assertEqual(Controller(self.root).command("bans"), [])

    def test_remote(self):
        key = self.root / "key"
        key.write_text(secrets.token_hex(32))
        server = listen(self.control, key, 0)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        addr, port = server.server_address
        self.assertEqual(addr, "127.0.0.1")
        self.assertEqual(remote(key, port, "status")["result"]["state"], "offline")
        self.assertIn("error", remote(key, port, "exec whoami"))
        key.write_text(secrets.token_hex(32))
        self.assertIn("error", remote(key, port, "ban 192.0.2.1"))
        self.assertEqual(self.control.command("bans"), [])


if __name__ == "__main__":
    unittest.main()
