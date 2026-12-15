import subprocess
import unittest
from unittest.mock import patch

import nvr_alert_map as camera


class ProbeTests(unittest.TestCase):
    def test_transient_rtsp_404_is_retried(self):
        first = subprocess.CalledProcessError(8, 'ffmpeg', stderr='RTSP: 404 Not Found')
        with patch('subprocess.check_output', side_effect=[first, 'frames']) as run, patch('time.sleep'):
            self.assertEqual(camera.decode_probe('rtsp://localhost/alert-map', 4, 15), 'frames')
        self.assertEqual(run.call_count, 2)

    def test_non_startup_error_stops_immediately(self):
        bad = subprocess.CalledProcessError(1, 'ffmpeg', stderr='invalid video')
        with patch('subprocess.check_output', side_effect=bad) as run, self.assertRaises(RuntimeError):
            camera.decode_probe('rtsp://localhost/alert-map', 4, 15)
        self.assertEqual(run.call_count, 1)
