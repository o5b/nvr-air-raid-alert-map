import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import alert_map
from district_render import SIZE, assign, data, render


class DistrictMapTests(unittest.TestCase):
    def setUp(self):
        self.geo = data()
        self.routes = self.geo['routes']
        self.now = datetime(2026, 11, 28, 11, 0, tzinfo=timezone.utc)

    def test_districts_and_coverage(self):
        self.assertEqual(len(self.geo['raions']), 139)
        routes = [r[2] for r in self.routes.values() if r[0] == 'district']
        self.assertEqual(len(routes), 118)
        self.assertEqual(len(set(routes)), 118)
        fills = dict(assign([]).fills)
        self.assertEqual(fills['UA8000'], 'none')
        self.assertEqual(fills['UA8500'], 'unknown')
        self.assertEqual(self.routes['volodimir-volinskii-raion'][2], 'UA0702')
        self.assertEqual(self.routes['krasnogradskii-raion'][2], 'UA6306')

    def test_district_only_and_oblast_overlap(self):
        row = {'slug': 'brovarskii-raion', 'type': 'district', 'level': 'red', 'oblast_slug': 'kyivska'}
        code = self.routes[row['slug']][2]
        fills = dict(assign([row]).fills)
        self.assertEqual([k for k, v in fills.items() if v == 'red'], [code])
        state = {'slug': 'kyivska', 'type': 'state', 'level': 'yellow', 'oblast_slug': 'kyivska'}
        self.assertEqual(assign([row, state]), assign([state, row]))
        fills = dict(assign([state, row]).fills)
        self.assertEqual(fills[code], 'red')
        self.assertTrue(all(fills[k] == 'yellow' for k in self.geo['by_region']['UA32'] if k != code))
        self.assertEqual(fills['UA8000'], 'none')

    def test_community_does_not_change_district_or_oblast_fill(self):
        for slug in ('vovcanska-teritorialna-gromada', 'm-xarkiv-ta-xarkivska-teritorialna-gromada'):
            route = self.routes[slug]
            self.assertEqual(route[1], 'point')
            row = {'slug': slug, 'type': route[0], 'level': 'red'}
            if route[0] == 'state':
                row['oblast_slug'] = slug  # provider may use its own city slug as parent
            actual = assign([row])
            self.assertEqual(actual.fills, assign([]).fills)
            self.assertEqual(dict(actual.dots), {route[2]: 'red'})
            self.assertEqual(actual.unlocated, 0)

    def test_ambiguous_and_new_alerts_do_not_show_all_clear(self):
        slug = 'berezanska-teritorialna-gromada'
        route = self.routes[slug]
        self.assertEqual(route[1], 'unlocated')
        actual = assign([{'slug': slug, 'type': 'community', 'level': 'red'}])
        self.assertFalse(actual.dots)
        self.assertEqual(actual.unlocated, 1)
        self.assertTrue(all(dict(actual.fills)[k] == 'unknown' for k in route[2]))
        active = {'slug': 'brovarskii-raion', 'type': 'district', 'level': 'red', 'oblast_slug': 'kyivska'}
        unknown = {'slug': 'new-unmapped-community', 'type': 'community', 'level': 'red'}
        result = assign([active, unknown])
        self.assertEqual(dict(result.fills)[self.routes[active['slug']][2]], 'red')
        self.assertNotIn('none', dict(result.fills).values())
        self.assertEqual(result.unlocated, 1)

    def test_snapshot_date_and_empty_fresh_data(self):
        payload = {'updated_at': '2026-11-28T11:00:00Z', 'alerts': [], 'active': 0}
        stamp, result = alert_map.parse(payload, self.now)
        self.assertEqual(stamp, self.now)
        self.assertIsNotNone(result)
        with self.assertRaises(ValueError):
            alert_map.parse(payload, self.now + timedelta(seconds=121))
        with self.assertRaises(ValueError):
            alert_map.parse(dict(payload, active=1), self.now)
        expected = {(0, 0): (11, 19, 36)}
        for snapshot in (None, result, alert_map.demo_statuses()):
            image = render(stamp, snapshot, self.now, alert_map.ZONE, demo=bool(snapshot))
            self.assertEqual(image.size, SIZE)
            self.assertEqual(image.getpixel((0, 0)), expected[(0, 0)])

    def test_provider_stale_flag_or_expired_upstream_hides_previous_data(self):
        good = {
            'updated_at': '2026-11-28T11:00:00Z',
            'alerts': [],
            'active': 0,
            'stale': False,
            'source_updated_at': '2026-11-28T10:59:50Z',
        }
        stamp, _ = alert_map.parse(good, self.now)
        self.assertEqual(stamp, self.now - timedelta(seconds=10))
        for fields in (
            {'stale': True},
            {'stale': 'false'},
            {'source_updated_at': None},
            {'source_updated_at': '2026-11-28T10:57:10Z'},
        ):
            with self.subTest(fields=fields), self.assertRaises((ValueError, TypeError)):
                alert_map.parse({**good, **fields}, self.now)

    def test_deeply_nested_json_hides_data_and_recovers(self):
        import json
        from contextlib import redirect_stderr
        from io import StringIO

        monitor = alert_map.Monitor()
        # Decoder limits vary: some builds accept the nesting and reject the schema instead.
        depth = sys.getrecursionlimit() + 1
        body = b'[' * depth + b']' * depth
        self.assertLessEqual(len(body), 256 * 1024)

        def nested_response():
            return alert_map.parse(json.loads(body), self.now)

        def decoder_limit():
            raise RecursionError('JSON nesting limit')

        for load in (nested_response, decoder_limit):
            with self.subTest(load=load.__name__):
                monitor.update(lambda: (self.now, assign([])))
                self.assertIsNotNone(monitor.view(self.now)[1])
                with redirect_stderr(StringIO()):
                    monitor.update(load)
                self.assertIsNone(monitor.view(self.now)[1])

                recovered = alert_map.demo_statuses()
                monitor.update(lambda: (self.now, recovered))
                self.assertEqual(monitor.view(self.now)[1], recovered)

    def test_outage_and_recovery(self):
        from contextlib import redirect_stderr
        from io import StringIO

        monitor = alert_map.Monitor()

        def fail():
            raise OSError('offline')

        def good():
            return self.now, assign([])

        monitor.update(good)
        self.assertIsNotNone(monitor.view(self.now)[1])
        with redirect_stderr(StringIO()):
            monitor.update(fail)
        self.assertIsNone(monitor.view(self.now)[1])
        monitor.update(good)
        self.assertIsNotNone(monitor.view(self.now)[1])
        self.assertIsNone(monitor.view(self.now + timedelta(seconds=121))[1])


if __name__ == '__main__':
    unittest.main()
