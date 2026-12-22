"""Move the legacy de-icing log into Pixeltable, one scheduled tick at a time.

    python pipeline.py seed                                   write data/legacy.sqlite
    python pipeline.py loop --start 2026-11-01T07:00:00Z --ticks 4
    python pipeline.py tick --at 2026-11-01T17:00:00Z         what cron runs
    python pipeline.py verify                                 compare Pixeltable with SQLite
    python pipeline.py report

--target takes a catalog directory: a local one such as deicing, or one in a Pixeltable Cloud database.
"""

from __future__ import annotations

import argparse
import base64
import os
import sqlite3
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pixeltable as pxt
import pixeltable.functions as pxtf

from app import HoldoverAlerts, PipelineRuns, TableModel, Treatments, pad_load
from legacy import write_legacy_db

ROOT = Path(__file__).parent
LEGACY_DB = ROOT / 'data' / 'legacy.sqlite'
OVERLAP = 2  # rows re-read behind the watermark on each tick; the primary key makes the overlap harmless
COLUMNS = (
    'id AS treatment_id, airport, tz, aircraft, fluid, liters, holdover_min, utc_offset, started_local, ended_local, '
    'takeoff_local'
)


def parse_utc(text: str) -> datetime:
    return datetime.fromisoformat(text.replace('Z', '+00:00')).astimezone(timezone.utc)


def read_legacy(after_id: int, until: datetime) -> list[dict]:
    with sqlite3.connect(LEGACY_DB) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute(
            f'SELECT {COLUMNS} FROM deice_log WHERE id > ? AND logged_at <= ? ORDER BY id',
            (after_id, until.strftime('%Y-%m-%dT%H:%M:%SZ')),
        )
        return [dict(r) for r in rows]


def run_tick(at: datetime) -> None:
    last = PipelineRuns.select(top=pxtf.max(PipelineRuns.watermark)).collect()['top'][0] or 0
    rows = read_legacy(last - OVERLAP, at)
    inserted = skipped = 0
    if rows:
        stats = Treatments.insert(rows, if_exists='ignore').row_count_stats
        inserted, skipped = stats.inserted_rows, stats.skipped_rows
    run = {
        'run_id': at.strftime('%Y-%m-%dT%H:%M:%SZ'),
        'tick_at': at,
        'scanned': len(rows),
        'inserted': inserted,
        'skipped': skipped,
        'watermark': max([last, *(r['treatment_id'] for r in rows)]),
    }
    logged = PipelineRuns.insert([run], if_exists='ignore').row_count_stats.inserted_rows
    note = '' if logged else ' (tick already logged)'
    print(f"{run['run_id']}  scanned={len(rows)} inserted={inserted} skipped={skipped} watermark={run['watermark']}{note}")


def verify() -> bool:
    with sqlite3.connect(LEGACY_DB) as conn:
        want = {a: (n, round(l, 3)) for a, n, l in conn.execute(
            'SELECT airport, COUNT(*), SUM(liters) FROM deice_log GROUP BY airport')}
    got = {
        r['airport']: (r['n'], round(r['liters'], 3))
        for r in Treatments.group_by(Treatments.airport)
        .select(Treatments.airport, n=pxtf.count(Treatments.treatment_id), liters=pxtf.sum(Treatments.liters))
        .collect()
    }
    for airport in sorted(want.keys() | got.keys()):
        mark = 'ok' if want.get(airport) == got.get(airport) else 'MISMATCH'
        print(f'{airport}  sqlite={want.get(airport)}  pixeltable={got.get(airport)}  {mark}')
    return want == got


def report() -> None:
    airports = Treatments.select(Treatments.airport).distinct().order_by(Treatments.airport).collect()['airport']
    for airport in airports:
        print(f'\n{airport}: pad load by local hour')
        print(pxt.eval_udf(pad_load, airport))
    print('\nTook off after the holdover time expired')
    print(HoldoverAlerts.select(HoldoverAlerts.airport, HoldoverAlerts.aircraft, HoldoverAlerts.fluid,
                                HoldoverAlerts.minutes_over).collect())
    print('\nPipeline runs')
    print(PipelineRuns.order_by(PipelineRuns.tick_at).select(
        PipelineRuns.run_id, PipelineRuns.scanned, PipelineRuns.inserted, PipelineRuns.skipped).collect())


def trace_to_langfuse() -> None:
    """Export Pixeltable spans over OTLP. Needs pixeltable[otel] and the LANGFUSE_* variables."""
    import opentelemetry.instrumentation.pixeltable as pxt_otel

    token = base64.b64encode(f"{os.environ['LANGFUSE_PUBLIC_KEY']}:{os.environ['LANGFUSE_SECRET_KEY']}".encode()).decode()
    pxt_otel.init(
        endpoint=os.environ['LANGFUSE_BASE_URL'].rstrip('/') + '/api/public/otel',
        headers=f'Authorization=Basic {token},x-langfuse-ingestion-version=4',
        service_name='deicing-pad-log',
        span_level='debug',
        metrics=False,
    )


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--target', default='deicing')
    ap.add_argument('--trace', action='store_true', help='export spans to Langfuse')
    sub = ap.add_subparsers(dest='cmd', required=True)
    sub.add_parser('seed')
    tick = sub.add_parser('tick')
    tick.add_argument('--at', help='tick time, ISO 8601 UTC (default: now)')
    loop = sub.add_parser('loop')
    loop.add_argument('--start', required=True)
    loop.add_argument('--ticks', type=int, default=4)
    loop.add_argument('--every', type=float, default=3600, help='scheduled seconds between ticks')
    loop.add_argument('--sleep', type=float, default=0.0, help='real seconds to wait between ticks')
    sub.add_parser('verify')
    sub.add_parser('report')
    args = ap.parse_args()

    if args.cmd == 'seed':
        LEGACY_DB.parent.mkdir(exist_ok=True)
        print(f'wrote {write_legacy_db(LEGACY_DB)} rows to {LEGACY_DB.relative_to(ROOT)}')
        return 0

    if args.trace:
        trace_to_langfuse()
    TableModel.bind_all(args.target)
    ok = True
    if args.cmd == 'tick':
        run_tick(parse_utc(args.at) if args.at else datetime.now(timezone.utc).replace(microsecond=0))
    elif args.cmd == 'loop':
        for i in range(args.ticks):
            run_tick(parse_utc(args.start) + timedelta(seconds=i * args.every))
            time.sleep(args.sleep)
    elif args.cmd == 'verify':
        ok = verify()
    else:
        report()
    if args.trace:
        from opentelemetry import trace

        trace.get_tracer_provider().force_flush()
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
