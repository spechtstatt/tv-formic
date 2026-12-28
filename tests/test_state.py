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
                             {'version': 3, 'last_channel_id': 'france24',
                              'unavailable_since': {}, 'channel_failures': {}})
            if os.name != 'nt':
                self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)
            self.assertEqual(list(path.parent.iterdir()), [path])

    def test_reads_previous_state_version_and_preserves_channel_on_migration(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'state.json'
            path.write_text(json.dumps({'version': 1, 'last_channel_id': 'orf2'}))
            store = StateStore(path)
            self.assertEqual(store.load_channel_id(), 'orf2')
            store.save_unavailable_since({'orf1': 1000.0})
            self.assertEqual(json.loads(path.read_text()), {
                'version': 3, 'last_channel_id': 'orf2',
                'unavailable_since': {'orf1': 1000.0}, 'channel_failures': {},
            })

    def test_temporary_unavailability_survives_restart_expires_and_clears_on_success(self):
        channels = [SimpleNamespace(id='a', name='A', icon=None, source={}),
                    SimpleNamespace(id='b', name='B', icon=None,
                                    source={'simulate': 'unavailable'})]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'state.json'
            store = StateStore(path)
            monotonic, wall = [0.0], [1000.0]
            controller = Controller(SimpleNamespace(language='fr', channels=channels),
                                    SimulatedPlayer(clock=lambda: monotonic[0]),
                                    state_store=store, clock=lambda: monotonic[0],
                                    wall_clock=lambda: wall[0], retry_limit=0)
            controller.action('right')
            controller.action('confirm')
            monotonic[0], wall[0] = 2.0, 1002.0
            self.assertEqual(controller.snapshot()['channels'][1]['status'], 'unavailable')
            self.assertEqual(store.load_unavailable_since(), {'b': 1002.0})

            restarted = Controller(SimpleNamespace(language='fr', channels=channels),
                                   SimulatedPlayer(clock=lambda: 0.0), state_store=store,
                                   clock=lambda: 0.0, wall_clock=lambda: 1010.0)
            self.assertEqual(restarted.snapshot()['channels'][1]['status'], 'unavailable')

            channels[1].source = {}
            recovered_clock = [0.0]
            recovered = Controller(SimpleNamespace(language='fr', channels=channels),
                                   SimulatedPlayer(clock=lambda: recovered_clock[0]),
                                   state_store=store, clock=lambda: recovered_clock[0],
                                   wall_clock=lambda: 1010.0)
            recovered.action('confirm')
            recovered_clock[0] = 2.0
            self.assertEqual(recovered.snapshot()['channels'][1]['status'], 'available')
            self.assertEqual(store.load_unavailable_since(), {})

            store.save_unavailable_since({'b': 1002.0})
            expired = Controller(SimpleNamespace(language='fr', channels=channels),
                                 SimulatedPlayer(clock=lambda: 0.0), state_store=store,
                                 clock=lambda: 0.0, wall_clock=lambda: 4603.0)
            self.assertEqual(expired.snapshot()['channels'][1]['status'], 'available')
            self.assertEqual(store.load_unavailable_since(), {})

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
