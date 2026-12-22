"""Writes the legacy SQLite log that the pipeline migrates: three airports, including the repeated 01:00 hour
of the US clock change on 2026-11-01 and one flight that never took off."""

from __future__ import annotations

import sqlite3
from pathlib import Path

DDL = """
CREATE TABLE deice_log (
    id INTEGER PRIMARY KEY, airport TEXT, tz TEXT, aircraft TEXT, fluid TEXT, liters REAL, holdover_min REAL,
    utc_offset TEXT, started_local TEXT, ended_local TEXT, takeoff_local TEXT, logged_at TEXT)
"""

# logged_at is UTC: the moment the pad operator closed the entry
ROWS = [
    (1, 'DEN', 'America/Denver', 'N481PX', 'Type I', 210.0, 11.0, '-0600', '2026-11-01 00:40', '2026-11-01 00:52', '2026-11-01 01:01', '2026-11-01T06:55:00Z'),
    (2, 'DEN', 'America/Denver', 'N702PX', 'Type IV', 340.5, 45.0, '-0600', '2026-11-01 01:30', '2026-11-01 01:44', '2026-11-01 01:58', '2026-11-01T07:46:00Z'),
    (3, 'DEN', 'America/Denver', 'N118PX', 'Type I', 198.0, 11.0, '-0700', '2026-11-01 01:30', '2026-11-01 01:41', '2026-11-01 01:55', '2026-11-01T08:43:00Z'),
    (4, 'ZRH', 'Europe/Zurich', 'HB-PXA', 'Type II', 275.0, 30.0, '+0100', '2026-11-01 09:05', '2026-11-01 09:20', '2026-11-01 09:47', '2026-11-01T08:22:00Z'),
    (5, 'CTS', 'Asia/Tokyo', 'JA82PX', 'Type IV', 410.0, 40.0, '+0900', '2026-11-01 17:50', '2026-11-01 18:09', '2026-11-01 18:52', '2026-11-01T09:12:00Z'),
    (6, 'ZRH', 'Europe/Zurich', 'HB-PXB', 'Type I', 160.0, 11.0, '+0100', '2026-11-01 10:15', '2026-11-01 10:24', None, '2026-11-01T09:26:00Z'),
    (7, 'CTS', 'Asia/Tokyo', 'JA83PX', 'Type I', 185.0, 11.0, '+0900', '2026-11-01 23:55', '2026-11-02 00:06', '2026-11-02 00:14', '2026-11-01T15:08:00Z'),
    (8, 'DEN', 'America/Denver', 'N481PX', 'Type IV', 355.0, 45.0, '-0700', '2026-11-01 09:10', '2026-11-01 09:26', '2026-11-01 09:49', '2026-11-01T16:28:00Z'),
]


def write_legacy_db(path: Path) -> int:
    path.unlink(missing_ok=True)
    with sqlite3.connect(path) as conn:
        conn.execute(DDL)
        conn.executemany(f"INSERT INTO deice_log VALUES ({', '.join('?' * 12)})", ROWS)
    return len(ROWS)
