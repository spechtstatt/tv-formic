import unittest
from unittest.mock import MagicMock, patch

from tvformic.cursor import CursorHider


class CursorHiderTests(unittest.TestCase):
    @patch.dict('os.environ', {'DISPLAY': ':0'})
    @patch('tvformic.cursor.shutil.which', return_value='/usr/bin/unclutter-classic')
    @patch('tvformic.cursor.subprocess.Popen')
    def test_starts_with_idle_timeout_and_stops_owned_process(self, popen, which):
        process = MagicMock()
        process.poll.return_value = None
        popen.return_value = process
        hider = CursorHider()
        hider.start()
        self.assertEqual(popen.call_args.args[0], ['/usr/bin/unclutter-classic', '-idle', '2', '-root'])
        hider.stop()
        process.terminate.assert_called_once()
        process.wait.assert_called_once()
        hider.stop()
        process.terminate.assert_called_once()

    @patch.dict('os.environ', {}, clear=True)
    @patch('tvformic.cursor.subprocess.Popen')
    def test_no_display_does_not_start_a_process(self, popen):
        CursorHider().start()
        popen.assert_not_called()
