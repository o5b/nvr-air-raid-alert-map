#!/usr/bin/env python3
"""Supplementary air-alert map by oblast, district and community."""

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from http.client import HTTPException
from io import BytesIO
from pathlib import Path
from threading import Lock, Thread
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from district_render import LABELS, assign, render

API = 'https://tryvoha.online/api/v1/alerts'
POLL, MAX_AGE = 35, 120
ZONE = ZoneInfo('Europe/Kyiv')


def fresh(stamp, now):
    return stamp is not None and stamp.tzinfo is not None and -15 <= (now - stamp).total_seconds() <= MAX_AGE


def timestamp(raw_stamp, now):
    # Python 3.10 does not parse the trailing UTC Z.
    if isinstance(raw_stamp, str) and raw_stamp.endswith('Z'):
        raw_stamp = raw_stamp[:-1] + '+00:00'
    stamp = datetime.fromisoformat(raw_stamp)
    if not fresh(stamp, now):
        raise ValueError('snapshot timestamp missing, old or in the future')
    return stamp


def parse(payload, now):
    if payload.get('stale', False) is not False:
        raise ValueError('provider flagged the snapshot as stale')
    rows = payload['alerts']
    stamp = timestamp(payload['updated_at'], now)
    # An API cache refresh does not mean the upstream source has refreshed.
    if 'source_updated_at' in payload:
        stamp = min(stamp, timestamp(payload['source_updated_at'], now))
    if not isinstance(rows, list) or type(payload['active']) is not int or payload['active'] != len(rows):
        raise ValueError('alert list is malformed or incomplete')
    return stamp, assign(rows)


def fetch():
    with urlopen(
        Request(API, headers={'User-Agent': 'NVR air alert map/1.0', 'Accept': 'application/json'}), timeout=5
    ) as response:
        if response.url != API or response.headers.get_content_type() != 'application/json':
            raise ValueError('unexpected URL or content type')
        body = response.read(256 * 1024 + 1)
    if len(body) > 256 * 1024:
        raise ValueError('unexpected snapshot size')
    return parse(json.loads(body), datetime.now(timezone.utc))


class Monitor:
    def __init__(self):
        self.stamp = None
        self.statuses = None
        self.lock = Lock()

    def update(self, load=fetch):
        try:
            stamp, statuses = load()
        except (
            OSError,
            HTTPException,
            ValueError,
            KeyError,
            AttributeError,
            TypeError,
            OverflowError,
            RecursionError,
        ) as exc:
            print(f'Alert data unavailable: {type(exc).__name__}', file=sys.stderr, flush=True)
            with self.lock:
                self.statuses = None
            return
        with self.lock:
            self.stamp, self.statuses = stamp, statuses

    def view(self, now):
        with self.lock:
            stamp, statuses = self.stamp, self.statuses
        return stamp, statuses if fresh(stamp, now) else None

    def run(self):
        while True:
            self.update()
            time.sleep(POLL)


def demo_statuses():
    return assign(
        [
            {'slug': 'lvivska', 'type': 'state', 'level': 'red'},
            {'slug': 'brovarskii-raion', 'type': 'district', 'level': 'yellow', 'oblast_slug': 'kyivska'},
            {'slug': 'baxmutskii-raion', 'type': 'district', 'level': 'red', 'oblast_slug': 'donecka-oblast'},
            {
                'slug': 'vovcanska-teritorialna-gromada',
                'type': 'community',
                'level': 'yellow',
                'oblast_slug': 'xarkivska-oblast',
            },
        ]
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--language', choices=LABELS, default='en')
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--preview', type=Path, help='write one PNG from live public status data')
    mode.add_argument(
        '--demo', type=Path, help='write one explicitly marked simulated PNG without network access'
    )
    mode.add_argument('--no-data', type=Path, help='write one loss-of-data PNG without network access')
    mode.add_argument('--frames', action='store_true', help='write PNG frames to stdout at 1 fps')
    mode.add_argument('--demo-frames', action='store_true', help='offline stream of simulated frames')
    opts = parser.parse_args()
    monitor = Monitor()
    if not (opts.frames or opts.demo_frames):
        if opts.preview:
            monitor.update()
        now = datetime.now(timezone.utc)
        stamp, statuses = monitor.view(now)
        if opts.demo:
            statuses = demo_statuses()
        output = opts.preview or opts.no_data or opts.demo
        render(stamp, statuses, now, ZONE, demo=bool(opts.demo), language=opts.language).save(output)
        state = (
            'simulation only' if opts.demo else ('API timestamp validated' if statuses else 'no fresh data')
        )
        print(f'{output}: {state}')
        return 2 if opts.preview and not statuses else 0
    if opts.demo_frames:
        simulated = demo_statuses()
    else:
        Thread(target=monitor.run, daemon=True).start()
    try:
        while True:
            started = time.monotonic()
            now = datetime.now(timezone.utc)
            stamp, statuses = (None, simulated) if opts.demo_frames else monitor.view(now)
            image = render(stamp, statuses, now, ZONE, demo=opts.demo_frames, language=opts.language)
            frame = BytesIO()
            image.save(frame, format='PNG', compress_level=1)
            sys.stdout.buffer.write(frame.getbuffer())
            sys.stdout.buffer.flush()
            time.sleep(max(0, 1 - (time.monotonic() - started)))
    except BrokenPipeError:
        sys.stdout.close()


if __name__ == '__main__':
    sys.exit(main())
