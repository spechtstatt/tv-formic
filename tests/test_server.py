import http.client
import json
from pathlib import Path
import threading
import tempfile
import unittest

from tvformic.config import load_config
from tvformic.controller import Controller
from tvformic.playback import SimulatedPlayer
from tvformic.server import make_server


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        config = load_config(Path(__file__).parents[1] / 'config/channels.json')
        cls.tempdir = tempfile.TemporaryDirectory()
        cls.icon_dir = Path(cls.tempdir.name)
        (cls.icon_dir / 'sample.png').write_bytes(b'fake-png-content')
        cls.server = make_server(Controller(config, SimulatedPlayer(delay=0)), 0, cls.icon_dir)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join()
        cls.server.server_close()
        cls.tempdir.cleanup()

    def request(self, method, path, body=None, headers=None):
        client = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=3)
        client.request(method, path, body=body, headers=headers or {})
        response = client.getresponse()
        result = response.status, response.read()
        client.close()
        return result

    def test_dashboard_and_simulated_action_round_trip(self):
        code, html = self.request('GET', '/')
        self.assertEqual(code, 200)
        self.assertIn(b'channel-list', html)
        code, body = self.request('POST', '/api/action', json.dumps({'action': 'confirm'}),
                                  {'Content-Type': 'application/json'})
        self.assertEqual(code, 200)
        state = json.loads(body)
        self.assertEqual(state['view'], 'playing')
        self.assertEqual(state['mode'], 'simulation')
        self.assertIn('simulation', state['strings']['simulated'].lower())
        self.assertEqual(state['strings']['connecting'], 'Connexion à')
        self.assertNotIn('source', state['channels'][0])
        self.request('POST', '/api/action', json.dumps({'action': 'home'}),
                     {'Content-Type': 'application/json'})

    def test_local_icons_are_served_without_exposing_other_paths(self):
        code, data = self.request('GET', '/icons/sample.png')
        self.assertEqual((code, data), (200, b'fake-png-content'))
        code, _ = self.request('GET', '/icons/../sample.png')
        self.assertEqual(code, 404)

    def test_cross_origin_actions_and_unknown_files_are_rejected(self):
        code, _ = self.request('POST', '/api/action', json.dumps({'action': 'home'}),
                               {'Content-Type': 'application/json', 'Origin': 'https://other.invalid'})
        self.assertEqual(code, 403)
        code, _ = self.request('GET', '/../../config/channels.json')
        self.assertEqual(code, 404)


if __name__ == '__main__':
    unittest.main()
