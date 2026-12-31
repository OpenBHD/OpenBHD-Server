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

    def test_bot_slots_and_limits(self):
        for cmd in ("bots -1", "bots 2", "skill 0", "skill 4", "slots 1", "rate 45",
                    "frags 2", "minutes 2", "freeze 1", "freeze 2", "inspect 7"):
            with self.assertRaises(ValueError):
                self.ctl.command(cmd)
        self.assertEqual(self.ctl.process.stdin.getvalue(), "")
        self.ctl.command("skill 3")
        self.ctl.command("bots 1")
        self.assertEqual((self.ctl.pending.players, self.ctl.pending.bots, self.ctl.pending.skill), (2, 1, 3))
        self.assertEqual(self.ctl.process.stdin.getvalue(), "skill 3\nstop\n")

    def test_large_rosters(self):
        for mode, valid in (("coop", range(2, 5)), ("tdm", range(4, 33, 2)), ("dm", range(2, 33))):
            for size in range(1, 34):
                cfg = self.ctl.next_settings("mode", mode)
                cfg.players, cfg.bots = size, size - 1
                if size in valid:
                    self.assertEqual(self.ctl.prepare(cfg).players, size)
                else:
                    with self.assertRaises(ValueError):
                        self.ctl.prepare(cfg)
        self.ctl.settings = self.ctl.prepare(self.ctl.next_settings("mode", "dm"))
        self.ctl.settings.players, self.ctl.settings.bots = 32, 31
        small = self.ctl.prepare(self.ctl.next_settings("mode", "coop"))
        self.assertEqual((small.players, small.bots), (4, 3))
        self.ctl.stats["players"] = [{"id": 32}]
        for cmd in ("freeze 32", "unfreeze 32", "kick 32"):
            self.ctl.command(cmd)
        self.assertIn("kick 32", self.ctl.process.stdin.getvalue())
        with self.assertRaises(ValueError):
            self.ctl.command("kick 33")

    def test_player_administration(self):
        self.ctl.stats["players"] = [{"id": 1, "violations": 4}, {"id": 2, "bot": True}]
        self.assertEqual(self.ctl.command("inspect 1"), self.ctl.command("violations"))
        with self.assertRaises(ValueError):
            self.ctl.command("freeze 2")
        for cmd in ("freeze 1", "unfreeze 1", "lock", "unlock"):
            self.assertEqual(self.ctl.command(cmd), "Queued")
        self.assertEqual(self.ctl.process.stdin.getvalue(), "freeze 1\nunfreeze 1\nlock\nunlock\n")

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

    def test_mode_change(self):
        self.ctl.command("mode tdm")
        cfg = self.ctl.pending
        self.assertEqual((cfg.mode, cfg.players, cfg.mission), ("tdm", 4, "BH00"))
        self.assertFalse(cfg.rotation or cfg.revive)
        self.assertEqual(self.ctl.process.stdin.getvalue(), "stop\n")

    def test_arena_rotation(self):
        self.ctl.settings = self.ctl.prepare(self.ctl.next_settings("mode", "tdm"))
        self.assertIn("TDMM_01A", self.ctl.command("maps"))
        self.ctl.command("rotation tdmm_01a,tdmr_01a")
        self.assertEqual(self.ctl.next_settings("next").mission, "TDMM_01A")
        self.ctl.settings.mission = "TDMM_01A"
        self.assertEqual(self.ctl.next_settings("next").mission, "TDMR_01A")
        for cmd in ("map DMM_01A", "rotation TDMR_01A,DMM_01A", "map ../TDMR_01A"):
            with self.assertRaises(ValueError):
                self.ctl.command(cmd)
        self.assertFalse(self.ctl.process.stdin.getvalue())

    def test_invalid_arena(self):
        self.ctl.command("mode dm")
        cfg = self.ctl.settings = self.ctl.pending
        self.ctl.reason = ""
        for name, value in (("mode", "tdm"), ("mode", "unknown"), ("mission", "TS01"),
                            ("rotation", "BH01"), ("revive", True), ("mod", "thirdparty"),
                            ("frag_limit", 101), ("time_limit", 0)):
            with patch.object(cfg, name, value), self.assertRaises(ValueError):
                self.ctl.prepare(cfg)
        for cmd in ("mode other", "map BH01", "rotation BH00,TS01"):
            with self.assertRaises(ValueError):
                self.ctl.command(cmd)
        self.assertEqual(self.ctl.process.stdin.getvalue(), "stop\n")

    def test_arena_result(self):
        cfg = self.ctl.prepare(self.ctl.next_settings("mode", "dm"))
        cfg.rotation = "BH00"
        self.ctl.settings = cfg
        stats = dict(event="stats", result="win", mode="dm", winner=2, tick=88, seconds=2,
                     players=[dict(id=i, ip="127.0.0.1", frags=10 if i == 2 else 0,
                                   deaths=0 if i == 2 else 10, team=0) for i in (1, 2)])
        process = self.ctl.process
        process.stdout = io.StringIO(json.dumps(stats))
        process.wait.return_value = 0
        with patch.object(self.ctl, "start") as start:
            self.ctl.read(process)
            self.assertEqual(start.call_args.args[0].mode, "dm")
        row, = Controller(self.root).command("rounds")
        self.assertEqual((row["mode"], row["winner"], row["scores"][1]["frags"]), ("dm", 2, 10))
        self.assertNotIn("127.0.0.1", str(row))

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
