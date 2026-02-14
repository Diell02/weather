from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import aiofiles
import aiosqlite


class StorageError(Exception):
    pass

class CachedFileMissing(StorageError):
    pass

def _slugify_city(city: str) -> str:
    s = city.strip().lower()
    s = re.sub(r"[^a-z0-9]+", "_", s)
    return s.strip("_") or "city"


def _ts_compact(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


class LocalFileStore:
    def __init__(self, data_dir: Path):
        self.data_dir = data_dir

    async def save_json(self, city: str, dt_utc: datetime, payload: dict) -> Path:
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            filename = f"{_slugify_city(city)}_{_ts_compact(dt_utc)}.json"
            path = self.data_dir / filename

            payload = dict(payload)
            payload["storage_path"] = str(path)

            async with aiofiles.open(path, "w", encoding="utf-8") as f:
                await f.write(json.dumps(payload, ensure_ascii=False, indent=2))

            return path
        except Exception as e:
            raise StorageError(f"Failed to store JSON: {e}")

    async def read_json(self, path: str | Path) -> dict:
        try:
            p = Path(path)
            async with aiofiles.open(p, "r", encoding="utf-8") as f:
                return json.loads(await f.read())
        except FileNotFoundError:
            raise CachedFileMissing(f"Cached file missing on disk: {p}")
        except Exception as e:
            raise StorageError(f"Failed to read JSON: {e}")


@dataclass(frozen=True)
class EventRow:
    city_key: str
    ts_unix: int
    ts_iso: str
    file_path: str


class SQLiteEventLog:
    def __init__(self, db_path: Path):
        self.db_path = db_path

    async def init(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS weather_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    city_key TEXT NOT NULL,
                    ts_unix INTEGER NOT NULL,
                    ts_iso TEXT NOT NULL,
                    file_path TEXT NOT NULL
                );
                """
            )
            await db.execute(
                "CREATE INDEX IF NOT EXISTS idx_weather_city_ts ON weather_events(city_key, ts_unix);"
            )
            await db.commit()

    async def log_event(self, city_key: str, ts_unix: int, ts_iso: str, file_path: str) -> None:
        try:
            async with aiosqlite.connect(self.db_path) as db:
                await db.execute(
                    "INSERT INTO weather_events(city_key, ts_unix, ts_iso, file_path) VALUES (?, ?, ?, ?)",
                    (city_key, ts_unix, ts_iso, file_path),
                )
                await db.commit()
        except Exception as e:
            raise StorageError(f"Failed to log event: {e}")

    async def latest(self, city_key: str) -> Optional[EventRow]:
        async with aiosqlite.connect(self.db_path) as db:
            cur = await db.execute(
                "SELECT city_key, ts_unix, ts_iso, file_path FROM weather_events WHERE city_key=? ORDER BY ts_unix DESC LIMIT 1",
                (city_key,),
            )
            row = await cur.fetchone()
            await cur.close()

        if not row:
            return None
        return EventRow(city_key=row[0], ts_unix=int(row[1]), ts_iso=str(row[2]), file_path=str(row[3]))
