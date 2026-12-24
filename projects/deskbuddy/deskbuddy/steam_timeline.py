"""อ่านเหตุการณ์ในเกม (ฆ่า/ตาย) จากไฟล์ Steam Timeline

บางเกม เช่น Deadlock ปักหมุดตอนฆ่าและตายไว้ในแถบเวลาของ Steam Game Recording
ไฟล์นี้อ่านอย่างเดียว ไม่แก้ไฟล์ของ Steam และไม่ยุ่งกับหน่วยความจำของเกม

รูปแบบไฟล์ (Valve ไม่มีเอกสารทางการ อ้างอิงจากโปรเจกต์ของชุมชน):
    <Steam>/userdata/<id>/gamerecordings/timelines/timeline_<appid><วันที่>_<เวลา>.json
    {"daterecorded": "1760400462", "starttime": "0", "endtime": "29749",
     "entries": [{"id": "5", "time": "9456", "type": "event",
                  "icon": "...", "title": "...", "description": "..."}]}
time เป็นมิลลิวินาที ส่วนที่ถือว่านับจาก daterecorded เป็นการตีความ ยังไม่ได้ยืนยันกับไฟล์จริง

ตรวจกับไฟล์จริงในเครื่อง:  py -m deskbuddy.steam_timeline [--watch]
"""

from __future__ import annotations

import json
import os
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Iterable, Optional

DEADLOCK_APP_ID = 1422450
MAX_FILE_BYTES = 20_000_000

# ลำดับสำคัญ: ตรวจ "ตาย" ก่อน เพราะ "Killed by ..." มีคำว่า killed อยู่ด้วย
# เพิ่มคำเองได้ใน games.json: "events": {"death_words": [...], "kill_words": [...]}
DEATH_WORDS = ("killed by", "slain by", "died", "death", "you were killed", "ถูกฆ่า", "ถูกสังหาร", "ตาย")
KILL_WORDS = ("kill", "slain", "สังหาร", "ฆ่า")
# เหตุการณ์ที่มีคำว่า kill แต่ไม่ใช่การฆ่าของเรา
IGNORE_WORDS = ("assist", "ช่วยฆ่า", "ช่วยสังหาร")


@dataclass(frozen=True)
class GameEvent:
    kind: str  # kill | death
    at: datetime
    title: str = ""


@dataclass(frozen=True)
class Marker:
    """หมุดหนึ่งอันในไฟล์ ยังไม่ได้ตีความ"""

    key: tuple
    at: Optional[datetime]
    icon: str
    title: str
    description: str


def classify(icon: str, title: str, description: str = "", death_words=(), kill_words=()) -> Optional[str]:
    """คืน 'death' / 'kill' / None ถ้าไม่แน่ใจให้คืน None ดีกว่านับผิด"""
    icon_name = icon.lower().removeprefix("steam_")
    for text in (title.lower(), description.lower()):
        if not text:
            continue
        if any(w.lower() in text for w in (*death_words, *DEATH_WORDS)):
            return "death"
        if any(w in text for w in IGNORE_WORDS):
            return None
        if any(w.lower() in text for w in (*kill_words, *KILL_WORDS)):
            return "kill"
    return "death" if icon_name == "death" else None


def _entries(data: dict) -> list:
    entries = data.get("entries")
    if isinstance(entries, dict):  # Steam เขียนเพี้ยนเป็น {"0": {...}, "1": {...}} เป็นบางครั้ง
        entries = list(entries.values())
    if not isinstance(entries, list):
        return []
    return [e for e in entries if isinstance(e, dict)]


def _to_number(value) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def read_markers(path: Path) -> Optional[list]:
    """คืนหมุดทั้งหมดในไฟล์ หรือ None ถ้าอ่านไม่ได้ (เช่น Steam กำลังเขียนอยู่)"""
    try:
        if path.stat().st_size > MAX_FILE_BYTES:
            return None
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    base = _to_number(data.get("daterecorded"))
    markers = []
    for entry in _entries(data):
        if entry.get("type") != "event":
            continue
        offset = _to_number(entry.get("time"))
        at = None
        if base and offset is not None:
            try:
                at = datetime.fromtimestamp(base) + timedelta(milliseconds=offset)
            except (OverflowError, OSError, ValueError):
                at = None
        title = str(entry.get("title") or "")
        markers.append(
            Marker(
                key=(str(entry.get("id")), str(entry.get("time")), title),
                at=at,
                icon=str(entry.get("icon") or ""),
                title=title,
                description=str(entry.get("description") or ""),
            )
        )
    return markers


def steam_dir() -> Optional[Path]:
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam") as key:
            return Path(winreg.QueryValueEx(key, "SteamPath")[0])
    except (ImportError, OSError):
        return None


def timeline_dirs(steam: Optional[Path]) -> list:
    if steam is None:
        return []
    userdata = steam / "userdata"
    try:
        found = [*userdata.glob("*/gamerecordings/timelines"), userdata / "timelines"]
        return [d for d in found if d.is_dir()]
    except OSError:
        return []


class SteamTimelineWatcher:
    """ใช้คู่กับ DeathLogWatcher ได้: มี key / seek_end / reset_start / poll_events เหมือนกัน"""

    # Steam อาจเขียนไฟล์ตอนปิดเกม จึงต้องอ่านต่ออีกพักหลังเกมปิด
    reads_after_exit = True

    def __init__(self, app_id: int, folder: str = "", death_words: Iterable = (), kill_words: Iterable = ()):
        self.app_id = int(app_id)
        self.folder = str(folder or "").strip()
        self.death_words = tuple(str(w) for w in death_words if str(w).strip())
        self.kill_words = tuple(str(w) for w in kill_words if str(w).strip())
        self._signatures: dict = {}  # path -> (mtime_ns, size) ล่าสุดที่อ่านแล้ว
        self._seen: dict = {}  # path -> set ของ Marker.key
        self._since: Optional[datetime] = None  # เวลาที่เริ่มนับ
        self._baseline: set = set()  # ไฟล์เก่าที่ยังไม่ได้จำว่ามีหมุดอะไรอยู่แล้วบ้าง

    @property
    def key(self) -> tuple:
        return ("steam_timeline", self.app_id, self.folder, self.death_words, self.kill_words)

    def dirs(self) -> list:
        if self.folder:
            return [Path(os.path.expandvars(os.path.expanduser(self.folder)))]
        return timeline_dirs(steam_dir())

    def files(self) -> dict:
        """{path: (mtime_ns, size)} ของไฟล์ timeline ของเกมนี้"""
        out = {}
        for folder in self.dirs():
            try:
                for path in folder.glob(f"timeline_{self.app_id}*.json"):
                    stat = path.stat()
                    out[path] = (stat.st_mtime_ns, stat.st_size)
            except OSError:
                continue
        return out

    def seek_end(self, now: Optional[datetime] = None) -> None:
        """หมุดที่มีอยู่แล้วเป็นของเก่า นับเฉพาะที่เพิ่มหลังจากนี้"""
        self._since = now or datetime.now()
        files = self.files()
        self._signatures = dict(files)
        self._seen = {}
        self._baseline = set(files)
        # ไฟล์ล่าสุดคือไฟล์ที่น่าจะถูกเขียนต่อ จำหมุดไว้เลย ไฟล์อื่นค่อยจำตอนที่มันเปลี่ยน
        if files:
            self._remember(max(files, key=lambda p: files[p]))

    # ไฟล์ของรอบก่อน ๆ ยังอยู่ในโฟลเดอร์เสมอ เปิดเกมใหม่จึงต้องข้ามของเก่าเหมือนกัน
    reset_start = seek_end

    def _remember(self, path: Path) -> bool:
        markers = read_markers(path)
        if markers is None:
            self._signatures.pop(path, None)  # ลองใหม่รอบหน้า
            return False
        self._seen[path] = {m.key for m in markers}
        self._baseline.discard(path)
        return True

    def poll_events(self, now: datetime) -> list:
        events = []
        for path, signature in self.files().items():
            if self._signatures.get(path) == signature:
                continue
            if path in self._baseline:
                if self._remember(path):
                    self._signatures[path] = signature
                continue
            markers = read_markers(path)
            if markers is None:
                continue
            self._signatures[path] = signature
            seen = self._seen.setdefault(path, set())
            for marker in markers:
                if marker.key in seen:
                    continue
                seen.add(marker.key)
                kind = classify(marker.icon, marker.title, marker.description, self.death_words, self.kill_words)
                if kind:
                    events.append(GameEvent(kind, self._event_time(marker.at, now), marker.title))
        return sorted(events, key=lambda e: e.at)


    def _event_time(self, at: Optional[datetime], now: datetime) -> datetime:
        """หมุดใหม่ต้องเกิดหลังเริ่มนับและไม่เกินตอนนี้ ถ้าไม่ใช่แปลว่าตีความเวลาในไฟล์ผิด ให้ใช้เวลาที่เจอแทน"""
        if at is None or at > now:
            return now
        if self._since and at < self._since - timedelta(minutes=1):
            return now
        return at


# ----------------------------------------------------------------------
# ตัวช่วยตรวจ: ดูว่าไฟล์จริงมีข้อมูลฆ่า/ตายไหม และ Steam เขียนทันทีหรือเขียนหลังจบ
# แสดงผลบนจอเท่านั้น ไม่ส่งข้อมูลออกและไม่แก้ไฟล์ใด ๆ
# ----------------------------------------------------------------------
_KIND_LABELS = {"kill": "ฆ่า", "death": "ตาย", None: "ไม่นับ"}


def _describe(marker: Marker, watcher: SteamTimelineWatcher) -> str:
    kind = classify(marker.icon, marker.title, marker.description, watcher.death_words, watcher.kill_words)
    at = marker.at.strftime("%d/%m %H:%M:%S") if marker.at else "ไม่รู้เวลา"
    return f"  [{_KIND_LABELS[kind]}] {at}  icon={marker.icon!r} title={marker.title!r} desc={marker.description!r}"


def _report(watcher: SteamTimelineWatcher, limit: int = 40) -> None:
    dirs = watcher.dirs()
    if not dirs:
        print("ไม่พบโฟลเดอร์ timelines ของ Steam (อาจตั้งที่เก็บคลิปไว้ที่อื่น ให้ใส่ path ต่อท้าย --dir)")
        return
    for folder in dirs:
        print(f"โฟลเดอร์: {folder}")
    files = watcher.files()
    print(f"ไฟล์ของเกม {watcher.app_id}: {len(files)} ไฟล์")
    if not files:
        return
    latest = max(files, key=lambda p: files[p])
    print(f"ไฟล์ล่าสุด: {latest.name}")
    markers = read_markers(latest)
    if markers is None:
        print("อ่านไฟล์นี้ไม่ได้")
        return
    print(f"พบ {len(markers)} หมุด (แสดงไม่เกิน {limit} อันท้าย)")
    for marker in markers[-limit:]:
        print(_describe(marker, watcher))


def _watch(watcher: SteamTimelineWatcher) -> None:
    print("\nกำลังเฝ้าดู เปิดเกมเล่นได้เลย (กด Ctrl+C เพื่อหยุด)")
    known = {p: {m.key for m in read_markers(p) or []} for p in watcher.files()}
    signatures = watcher.files()
    while True:
        time.sleep(2)
        for path, signature in watcher.files().items():
            if signatures.get(path) == signature:
                continue
            markers = read_markers(path)
            if markers is None:
                continue
            signatures[path] = signature
            seen = known.setdefault(path, set())
            now = datetime.now()
            new = [m for m in markers if m.key not in seen]
            seen.update(m.key for m in new)
            print(f"{now:%H:%M:%S} ไฟล์เปลี่ยน: {path.name} (หมุดใหม่ {len(new)})")
            for marker in new:
                delay = f"  ช้ากว่าเหตุการณ์ {(now - marker.at).total_seconds():.0f} วินาที" if marker.at else ""
                print(_describe(marker, watcher) + delay)


def main(argv: Optional[list] = None) -> int:
    import argparse

    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="ดูว่า Steam Timeline ในเครื่องมีข้อมูลฆ่า/ตายไหม (อ่านอย่างเดียว)")
    parser.add_argument("app_id", nargs="?", type=int, default=DEADLOCK_APP_ID, help="เลขเกมบน Steam")
    parser.add_argument("--dir", default="", help="โฟลเดอร์ timelines ถ้าไม่ได้อยู่ที่เดิมของ Steam")
    parser.add_argument("--watch", action="store_true", help="เฝ้าดูต่อ เพื่อวัดว่า Steam เขียนไฟล์ช้าแค่ไหน")
    args = parser.parse_args(argv)
    watcher = SteamTimelineWatcher(args.app_id, args.dir)
    _report(watcher)
    if args.watch:
        try:
            _watch(watcher)
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
