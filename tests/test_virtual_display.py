import unittest
from unittest.mock import patch

from tvformic.virtual_display import VirtualDisplay


class VirtualDisplayTests(unittest.TestCase):
    @patch.dict('os.environ', {'DISPLAY': ':0'})
    def test_late_connected_display_does_not_expand_framebuffer(self):
        display = VirtualDisplay()
        display.executable = 'xrandr'
        commands = []
        def run(*args):
            commands.append(args)
            if args == ('--query',):
                return 'Screen 0: current 1366 x 768\nHDMI-2 connected primary 1366x768+0+0\n'
            if args == ('--listmonitors',):
                return 'Monitors: 1\n 0: +*HDMI-2 1366/698x768/393+0+0 HDMI-2\n'
            self.fail(f'unexpected display change: {args}')
        display._run = run
        self.assertIsNone(display.prepare({'x': 0, 'y': 0}, allow_create=False))
        self.assertEqual(commands, [('--query',), ('--listmonitors',)])

    @patch.dict('os.environ', {'DISPLAY': ':0'})
    def test_derives_geometry_and_restores_owned_monitor(self):
        display = VirtualDisplay()
        display.executable = 'xrandr'
        commands = []
        def run(*args):
            commands.append(args)
            if args == ('--query',):
                return 'Screen 0: minimum 320 x 200, current 1920 x 1080, maximum 16384 x 16384\nHDMI-1 connected 1920x1080+0+0\n'
            if args == ('--listmonitors',):
                return 'Monitors: 1\n 0: +HDMI-1 1920/500x1080/280+0+0 HDMI-1\n'
            return ''
        display._run = run
        self.assertEqual(display.prepare({'x': 0, 'y': 0}),
                         ({'x': 1920, 'y': 0, 'width': 1920, 'height': 1080},
                          {'x': 0, 'y': 0, 'width': 1920, 'height': 1080}))
        self.assertIn(('--fb', '3840x1080'), commands)
        display.close()
        self.assertEqual(commands[-2:], [('--delmonitor', 'TVFORMIC-VIRTUAL'), ('--fb', '1920x1080')])

    @patch.dict('os.environ', {'DISPLAY': ':0'})
    def test_multiple_outputs_are_left_untouched(self):
        display = VirtualDisplay()
        display.executable = 'xrandr'
        commands = []
        def run(*args):
            commands.append(args)
            return 'Screen 0: current 2560 x 800\nHDMI-1 connected 1280x800+0+0\nDP-1 connected 1280x800+1280+0\n'
        display._run = run
        self.assertIsNone(display.prepare({'x': 0, 'y': 0}))
        self.assertEqual(commands, [('--query',)])


if __name__ == '__main__':
    unittest.main()
