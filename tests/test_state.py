import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from tvformic.controller import Controller
from tvformic.playback import SimulatedPlayer
from tvformic.state import StateStore, default_state_path


class StateStoreTests(unittest.TestCase):
    def test_default_path_uses_xdg_state_home_when_set(self):
        self.assertEqual(default_state_path({'XDG_STATE_HOME': '/tmp/state'}),
                         Path('/tmp/state/tv-formic/state.json'))

    def test_saves_only_channel_id_atomically_with_private_permissions(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'state.json'
            store = StateStore(path)
            store.save_channel_id('france24')
            self.assertEqual(store.load_channel_id(), 'france24')
            self.assertEqual(json.loads(path.read_text()),
                             {'version': 1, 'last_channel_id': 'france24'})
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_malformed_or_unknown_channel_state_falls_back_to_first_channel(self):
        channels = [SimpleNamespace(id='a', name='A', icon=None, source={}),
                    SimpleNamespace(id='b', name='B', icon=None, source={})]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'state.json'
            path.write_text('{bad json')
            controller = Controller(SimpleNamespace(language='fr', channels=channels),
                                    SimulatedPlayer(), state_store=StateStore(path))
            self.assertEqual(controller.snapshot()['selected_index'], 0)
            controller.action('right')
            restored = Controller(SimpleNamespace(language='fr', channels=channels),
                                  SimulatedPlayer(), state_store=StateStore(path))
            self.assertEqual(restored.snapshot()['selected_index'], 1)


if __name__ == '__main__':
    unittest.main()
