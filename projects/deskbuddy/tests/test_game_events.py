"""ทดสอบการอ่าน Steam Timeline และการใช้เหตุการณ์ฆ่า/ตาย

ไฟล์ timeline ในเทสต์สร้างขึ้นตามรูปแบบที่ชุมชนบันทึกไว้ ไม่ใช่ไฟล์จริงจาก Deadlock
"""

import copy
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from deskbuddy import steam_timeline as st  # noqa: E402
from deskbuddy.games import load_games, save_games  # noqa: E402
from deskbuddy.storage import Stats  # noqa: E402
from test_deskbuddy import advance, greet, make_engine  # noqa: E402

T0 = datetime(2026, 11, 10, 14, 0, 0)
DL = {"Deadlock"}


def marker(i, seconds, title="", icon="", **extra):
    return dict({"id": str(i), "time": str(int(seconds * 1000)), "type": "event",
                 "icon": icon, "title": title, "description": ""}, **extra)


def write(folder, entries, name="timeline_142245020261110_140000.json", start=T0):
    data = {"daterecorded": str(int(start.timestamp())), "starttime": "0", "entries": entries, "endtime": "1"}
    path = Path(folder) / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


class ClassifyTests(unittest.TestCase):
    def test_titles(self):
        for title, expected in [
            ("Killed Haze", "kill"), ("Double Kill", "kill"), ("Killed by Haze", "death"), ("You died", "death"),
            ("ถูกสังหารโดย Haze", "death"), ("สังหาร Haze", "kill"), ("Kill Assist", None), ("Guardian destroyed", None),
        ]:
            self.assertEqual(st.classify("", title), expected, title)

    def test_icon_only(self):
        self.assertEqual(st.classify("death", ""), "death")
        self.assertEqual(st.classify("steam_death", "???"), "death")
        # ไอคอนฮีโร่อย่างเดียวบอกไม่ได้ว่าใครฆ่าใคร จึงไม่นับ
        self.assertIsNone(st.classify("haze_sm", "Haze"))

    def test_custom_words(self):
        self.assertEqual(st.classify("", "Muerto", death_words=("muerto",)), "death")


class WatcherTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.w = st.SteamTimelineWatcher(1422450, str(self.dir))
        self.now = T0 + timedelta(minutes=10)

    def test_only_new_markers_counted_once_with_real_time(self):
        write(self.dir, [marker(1, 5, "You died")])
        self.w.seek_end(T0)
        self.assertEqual(self.w.poll_events(self.now), [])
        entries = [marker(1, 5, "You died"), marker(2, 60, "Killed Haze"), marker(3, 90, "You died")]
        write(self.dir, entries)
        events = self.w.poll_events(self.now)
        self.assertEqual([(e.kind, e.at) for e in events],
                         [("kill", T0 + timedelta(seconds=60)), ("death", T0 + timedelta(seconds=90))])
        write(self.dir, entries + [marker(4, 95, type="gamemode")])
        self.assertEqual(self.w.poll_events(self.now), [])

    def test_new_file_after_start_and_other_games_ignored(self):
        self.w.seek_end(T0)
        write(self.dir, [marker(1, 5, "You died")])
        write(self.dir, [marker(1, 5, "You died")], name="timeline_73020261110_140000.json")
        self.assertEqual(len(self.w.poll_events(self.now)), 1)

    def test_old_file_that_changes_is_not_counted_as_new(self):
        import os

        old = write(self.dir, [marker(1, 5, "You died")], name="timeline_142245020261101_100000.json")
        os.utime(old, (1, 1))
        write(self.dir, [])
        self.w.seek_end(T0)
        old.touch()
        self.assertEqual(self.w.poll_events(self.now), [])

    def test_half_written_file_is_retried(self):
        self.w.seek_end(T0)
        path = write(self.dir, [marker(1, 5, "You died")])
        full = path.read_text(encoding="utf-8")
        path.write_text(full[:40], encoding="utf-8")
        self.assertEqual(self.w.poll_events(self.now), [])
        path.write_text(full, encoding="utf-8")
        self.assertEqual(len(self.w.poll_events(self.now)), 1)

    def test_entries_as_object(self):
        self.w.seek_end(T0)
        write(self.dir, {"0": marker(1, 5, "You died"), "1": marker(2, 9, "Killed Haze")})
        self.assertEqual([e.kind for e in self.w.poll_events(self.now)], ["death", "kill"])

    def test_impossible_times_fall_back_to_now(self):
        self.w.seek_end(T0)
        write(self.dir, [marker(1, 9e6, "You died"), marker(2, 1, "You died")], start=T0 - timedelta(days=30))
        self.assertEqual({e.at for e in self.w.poll_events(self.now)}, {self.now})

    def test_missing_folder(self):
        w = st.SteamTimelineWatcher(1422450, str(self.dir / "nope"))
        w.seek_end()
        self.assertEqual(w.poll_events(self.now), [])

    def test_finds_timeline_folder_per_steam_user(self):
        folder = self.dir / "userdata" / "123" / "gamerecordings" / "timelines"
        folder.mkdir(parents=True)
        self.assertEqual(st.timeline_dirs(self.dir), [folder])
        self.assertEqual(st.timeline_dirs(None), [])

    def test_check_command_prints_markers(self):
        write(self.dir, [marker(1, 5, "Killed Haze", "haze_sm")])
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(st.main(["--dir", str(self.dir)]), 0)
        self.assertIn("[ฆ่า]", out.getvalue())
        self.assertIn("haze_sm", out.getvalue())


class EngineEventTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.engine, self.stats = make_engine(tmp.name, T0, min_gap_minutes=0, idle_wait_seconds=0)
        self.t = greet(self.engine, T0)

    def play(self, minutes):
        self.t, found = advance(self.engine, self.t, minutes * 60, DL, stop_on_request=False)
        return found

    def close(self, seconds):
        self.t, found = advance(self.engine, self.t, seconds)
        return [r for _, r in found]

    def test_late_written_deaths_use_their_own_time(self):
        self.play(30)
        for ago in (29, 28, 27, 26, 25):
            self.engine.record_event("Deadlock", "death", self.t - timedelta(minutes=ago))
        self.assertEqual(self.play(1), [])  # เกิดนานแล้ว ไม่ใช่ตายรัว ๆ ตอนนี้
        for ago in (5, 4, 3, 2, 1):
            self.engine.record_event("Deadlock", "death", self.t - timedelta(minutes=ago))
        self.assertEqual([r.kind for _, r in self.play(1)], ["death"])

    def test_recap_after_closing(self):
        self.play(15)
        self.engine.record_event("Deadlock", "kill", self.t)
        self.engine.record_event("Deadlock", "kill", self.t)
        self.close(5)
        self.engine.record_event("Deadlock", "death", self.t)  # Steam เขียนตามมาหลังปิดเกม
        [request] = self.close(120)
        self.assertEqual(request.kind, "recap")
        self.assertIn("ฆ่าไป 2" if "ฆ่าไป" in request.text else "ฆ่า 2", request.text)
        self.assertIn("ตาย 1", request.text)
        self.assertNotIn("{", request.text)
        self.engine.answer(request, "dismiss", self.t)
        self.assertEqual(self.stats.day(self.t.date())["dismissed"], 0)
        self.assertEqual(self.close(900), [])
        self.assertIn("(ฆ่า 2 ครั้ง ตาย 1 ครั้ง)", self.engine.today_summary(self.t).text)

    def test_no_recap_when_short_empty_or_disabled(self):
        self.play(2)
        self.engine.record_event("Deadlock", "kill", self.t)
        self.assertEqual(self.close(900), [])
        self.play(15)
        self.assertEqual(self.close(900), [])
        self.engine.cfg["recap"]["enabled"] = False
        self.play(15)
        self.engine.record_event("Deadlock", "kill", self.t)
        self.assertEqual(self.close(900), [])

    def test_personality_without_recap_stays_quiet(self):
        del self.engine.msg.messages["recap"]
        self.play(15)
        self.engine.record_event("Deadlock", "kill", self.t)
        self.assertEqual(self.close(900), [])

    def test_kills_added_to_old_stats_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "stats.json"
            path.write_text(json.dumps({"games": {"Deadlock": {
                "total_seconds": 1, "sessions": 1, "daily": {}, "deaths_daily": {}}}}), encoding="utf-8")
            stats = Stats(path)
            stats.add_kill("Deadlock", T0.date())
            self.assertEqual(stats.kills_today("Deadlock", T0.date()), 1)


class WiringTests(unittest.TestCase):
    def test_games_json_keeps_events_through_save(self):
        games = load_games(ROOT / "games.json")
        with tempfile.TemporaryDirectory() as tmp:
            save_games(Path(tmp) / "g.json", games)
            again = load_games(Path(tmp) / "g.json")
        deadlock = next(g for g in again if g.name == "Deadlock")
        self.assertEqual(deadlock.events["app_id"], st.DEADLOCK_APP_ID)
        self.assertEqual(deadlock.processes, ["deadlock.exe"])

    def test_app_feeds_events_and_keeps_reading_after_exit(self):
        try:
            from deskbuddy import app as appmod
        except ImportError:
            self.skipTest("ไม่มี tkinter")
        with tempfile.TemporaryDirectory() as tmp:
            game = next(g for g in load_games(ROOT / "games.json") if g.name == "Deadlock")
            game.events = dict(game.events, folder=tmp)
            app = appmod.App.__new__(appmod.App)  # ไม่เปิดหน้าต่างจริง
            app.cfg = copy.deepcopy(appmod.load_config(Path(tmp) / "config.json"))
            app.engine = mock.Mock()
            app.watchers = {"Deadlock": appmod.make_watcher(game)}
            app._closed_at = {}
            app._prev_running = set()
            now = datetime.now()

            def scan(running, at):
                app._update_watchers(running, at)
                app._prev_running = running

            scan(DL, now)
            write(tmp, [marker(1, 1, "Killed Haze")], start=now)
            scan(DL, now + timedelta(seconds=10))
            write(tmp, [marker(1, 1, "Killed Haze"), marker(2, 12, "You died")], start=now)
            scan(set(), now + timedelta(seconds=20))
            self.assertEqual([c.args[:2] for c in app.engine.record_event.call_args_list],
                             [("Deadlock", "kill"), ("Deadlock", "death")])
            write(tmp, [marker(3, 13, "You died")], start=now)
            scan(set(), now + timedelta(hours=1))  # พ้นช่วงรอแล้ว
            self.assertEqual(app.engine.record_event.call_count, 2)

    def test_bad_events_config_is_ignored(self):
        try:
            from deskbuddy.app import make_watcher
        except ImportError:
            self.skipTest("ไม่มี tkinter")
        game = next(g for g in load_games(ROOT / "games.json") if g.name == "Deadlock")
        game.events = {"source": "steam_timeline"}
        self.assertIsNone(make_watcher(game))


if __name__ == "__main__":
    unittest.main()
