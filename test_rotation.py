import argparse
import io
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from control import Controller
from rotation import mod_map, playlist


class TestRotation(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.ctl = Controller(self.root)
        self.ctl.settings = argparse.Namespace(mission="BH01", rotation="BH01,TS01", mods=self.root,
                                               mod="default", rate=None, players=2)
        self.ctl.process = Mock(stdin=io.StringIO())

    def test_safe_selection(self):
        pack = self.root / "test"
        pack.mkdir()
        (pack / "ccbh01.bms").touch()
        self.assertEqual(mod_map(self.root, "test", "BH01"), pack.resolve() / "ccbh01.bms")
        for name in ("../test", ".", "test/ccbh01.bms", "invalid.name", "/etc"):
            with self.assertRaises(ValueError):
                mod_map(self.root, name, "BH01")
        try:
            (pack / "ccbh01.wac").symlink_to(self.root / "bans.txt")
        except OSError:
            self.skipTest("Symlinks not available")
        with self.assertRaises(ValueError):
            mod_map(self.root, "test", "BH01")

    def test_rotation(self):
        for seq in ("BH05", "BH00,BH00", "TS01,", "BH01,--help"):
            with self.assertRaises(ValueError):
                playlist(seq)
        self.ctl.command("rotation TS01,BH01")
        self.ctl.command("next")
        self.assertEqual(self.ctl.pending.mission, "TS01")
        self.assertEqual(self.ctl.process.stdin.getvalue(), "stop\n")

    def test_daily_restart(self):
        from datetime import datetime
        for bad in ("24:00", "9:00", "01:60", "0:0"):
            with self.assertRaises(ValueError):
                self.ctl.command("daily " + bad)
        self.ctl.command("daily 04:05")
        with patch("control.datetime") as clock:
            clock.now.return_value = datetime(2026, 9, 6, 4, 4)
            self.ctl.poll()
            self.assertIsNone(self.ctl.pending)
            clock.now.return_value = datetime(2026, 9, 6, 4, 5)
            self.ctl.poll()
            self.assertEqual(self.ctl.pending.daily, "04:05")
            self.ctl.pending = None
            self.ctl.reason = ""
            self.ctl.poll()
            self.assertIsNone(self.ctl.pending)
            clock.now.return_value = datetime(2026, 9, 7, 4, 5)
            self.ctl.poll()
            self.assertEqual(self.ctl.pending.daily, "04:05")
            self.ctl.reason = ""
            self.ctl.command("daily off")
            self.assertEqual(self.ctl.command("daily"), "off")

    def test_scheduled_restart(self):
        self.ctl.command("schedule 5 stop")
        self.ctl.command("cancel")
        self.assertIsNone(self.ctl.schedule)
        self.ctl.command("schedule 10 restart")
        self.assertEqual(self.ctl.snapshot()["scheduled"], "restart")
        with patch("control.time.monotonic", return_value=time.monotonic() + 601):
            self.ctl.poll()
            self.ctl.poll()
        self.assertEqual(self.ctl.pending.mission, "BH01")
        self.assertEqual(self.ctl.process.stdin.getvalue(), "stop\n")

    def test_failed_change_leaves_host_running(self):
        for request in ("map BH05", "mod ../folder", "schedule 0 next", "schedule 5 bash"):
            with self.assertRaises(ValueError):
                self.ctl.command(request)
        self.assertEqual(self.ctl.process.stdin.getvalue(), "")

    def test_end_report(self):
        line = dict(event="stats", result="victory", tick=125, seconds=3, players=[{"ip":"127.0.0.1"}])
        process = self.ctl.process
        process.stdout = io.StringIO(json.dumps(line))
        process.wait.return_value = 1
        with patch.object(self.ctl, "start") as start:
            self.ctl.read(process)
            self.assertEqual(start.call_args.args[0].mission, "TS01")
        saved = Controller(self.root).command("rounds")
        self.assertEqual(saved[0]["result"], "victory")
        self.assertNotIn("127.0.0.1", str(saved))


if __name__ == "__main__":
    unittest.main()
