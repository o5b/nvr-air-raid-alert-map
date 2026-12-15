import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from nvr_alert_map import StreamSettings, go2rtc_binary, options, stream_settings


class StreamSettingsTests(unittest.TestCase):
    def setUp(self):
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        self.path = Path(tmpdir.name) / 'config.json'

    def read(self, values, *args):
        self.path.write_text(json.dumps(values))
        return options(['--config', str(self.path), *args])

    def test_loopback_does_not_require_addresses(self):
        opts = options(['--bench'])
        self.assertEqual(opts.video, StreamSettings(1, 2))
        self.assertEqual((opts.lan, opts.recorder), ('127.0.0.2', '127.0.0.1'))
        opts = self.read({'lan': '10.0.0.1', 'recorder': '10.0.0.2'}, '--bench')
        self.assertEqual(opts.lan, '127.0.0.2')

    def test_one_frame_per_second_uses_correct_gop_and_probe(self):
        video = stream_settings({'fps': 1, 'gop_seconds': 2})
        self.assertEqual(video.keyint, 2)
        self.assertEqual(video.probe_frames, 4)
        self.assertEqual(StreamSettings(5, 1).keyint, 5)
        self.assertEqual(StreamSettings(10, 1).probe_frames, 20)

    def test_invalid_config_is_not_silently_accepted(self):
        for data in (
            {'fps': True},
            {'fps': 0},
            {'fps': 11},
            {'gop_seconds': 0},
            {'gop_seconds': 6},
            {'language': 'xx'},
            [],
            {'other': 7},
        ):
            with self.subTest(data=data), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.read(data, '--bench')

    def test_cli_overrides_config(self):
        opts = self.read(
            {'lan': '10.0.0.1', 'recorder': '10.0.0.2', 'language': 'uk', 'fps': 5},
            '--lan',
            '10.0.0.3',
            '--language',
            'ru',
        )
        self.assertEqual(opts.lan, '10.0.0.3')
        self.assertEqual(opts.recorder, '10.0.0.2')
        self.assertEqual(opts.language, 'ru')
        self.assertEqual(opts.video.fps, 5)

    def test_no_implicit_network_or_public_bind(self):
        for arg in (
            [],
            ['--lan', '10.0.0.1'],
            ['--demo'],
            ['--bench', '--lan', '10.0.0.1'],
            ['--lan', '10.0.0.1', '--recorder', '10.0.0.1'],
            ['--lan', '0.0.0.0', '--recorder', '10.0.0.2'],
            ['--lan', '10.0.0.1', '--recorder', '8.8.8.8'],
        ):
            with self.subTest(arg=arg), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                options(arg)

    def test_bad_binary_override_fails_closed(self):
        with patch.dict(os.environ, {'GO2RTC_BIN': str(self.path)}), self.assertRaises(ValueError):
            go2rtc_binary()
