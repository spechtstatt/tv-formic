"""Hide an idle pointer during a local X11 TV session when available."""
from __future__ import annotations

import logging
import os
from pathlib import Path
import shutil
import subprocess

LOG = logging.getLogger(__name__)


class CursorHider:
    def __init__(self):
        self._process = None

    def start(self):
        if not os.environ.get('DISPLAY'):
            return
        names = ('unclutter-classic',)
        executable = shutil.which('unclutter-classic')
        if not executable:
            for name in names:
                candidate = Path.home() / '.local' / 'bin' / name
                if candidate.is_file() and os.access(candidate, os.X_OK):
                    executable = str(candidate)
                    break
        if not executable:
            LOG.info('Install unclutter to hide the idle mouse pointer')
            return
        try:
            self._process = subprocess.Popen([executable, '-idle', '2', '-root'],
                                             stdin=subprocess.DEVNULL,
                                             stdout=subprocess.DEVNULL,
                                             stderr=subprocess.DEVNULL)
        except OSError:
            LOG.warning('Could not start idle pointer hiding', exc_info=True)

    def stop(self):
        process, self._process = self._process, None
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=2)
