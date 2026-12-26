"""Optional XRandR staging monitor for a single physical television output."""
from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
from pathlib import Path

LOG = logging.getLogger(__name__)
NAME = 'TVFORMIC-VIRTUAL'


class VirtualDisplay:
    def __init__(self):
        local = Path.home() / '.local/bin/xrandr'
        self.executable = shutil.which('xrandr') or (str(local) if local.is_file() and os.access(local, os.X_OK) else None)
        self.owned = False
        self.original_size = None
        self.geometry = None

    def _run(self, *args):
        return subprocess.run([self.executable, *args], check=True, text=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=5).stdout

    def prepare(self, dashboard):
        if not self.executable or not os.environ.get('DISPLAY'):
            return None
        try:
            query = self._run('--query')
            screen = re.search(r'current (\d+) x (\d+)', query)
            outputs = re.findall(r'^\S+ connected (?:primary )?(\d+)x(\d+)\+(\d+)\+(\d+)', query, re.M)
            # Avoid changing a desktop with multiple active physical monitors.
            if not screen or len(outputs) != 1:
                return None
            w, h, x, y = map(int, outputs[0])
            dx, dy = dashboard.get('x', 0), dashboard.get('y', 0)
            if not (x <= dx < x + w and y <= dy < y + h):
                return None
            monitors = self._run('--listmonitors')
            if NAME in monitors:
                match = re.search(r'TVFORMIC-VIRTUAL\s+(\d+)/\d+x(\d+)/\d+\+(\d+)\+(\d+)', monitors)
                if not match or tuple(map(int, match.groups())) != (w, h, x + w, y):
                    return None
            else:
                old_w, old_h = map(int, screen.groups())
                self.original_size = (old_w, old_h)
                self._run('--fb', f'{max(old_w, x + 2*w)}x{max(old_h, y + h)}')
                try:
                    self._run('--setmonitor', NAME, f'{w}/340x{h}/210+{x+w}+{y}', 'none')
                except (OSError, subprocess.SubprocessError):
                    self._run('--fb', f'{old_w}x{old_h}')
                    raise
                self.owned = True
            self.geometry = ({'x': x + w, 'y': y, 'width': w, 'height': h},
                             {'x': x, 'y': y, 'width': w, 'height': h})
            return self.geometry
        except (OSError, subprocess.SubprocessError, ValueError):
            LOG.warning('Virtual display could not be configured; using the regular browser view')
            return None

    def close(self):
        if not self.owned:
            return
        self.owned = False
        try:
            self._run('--delmonitor', NAME)
            self._run('--fb', f'{self.original_size[0]}x{self.original_size[1]}')
        except (OSError, subprocess.SubprocessError):
            LOG.warning('Could not restore the X display geometry')
