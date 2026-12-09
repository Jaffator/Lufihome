"""go2rtc stream registry tests (no go2rtc needed: a fake API on localhost).

Run from backend/: python -m unittest tests.test_go2rtc
"""
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, urlparse

from modules import go2rtc


class FakeGo2rtc:
    """Minimal go2rtc /api/streams: GET lists, PUT creates, DELETE removes."""

    def __init__(self):
        self.streams = {}
        self.calls = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _reply(self, code, body=b''):
                self.send_response(code)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                fake.calls.append(('GET', self.path))
                body = {name: {'producers': [{'url': src}], 'consumers': None}
                        for name, src in fake.streams.items()}
                self._reply(200, json.dumps(body).encode())

            def do_PUT(self):
                q = parse_qs(urlparse(self.path).query)
                fake.calls.append(('PUT', q['name'][0]))
                fake.streams[q['name'][0]] = q['src'][0]
                # real go2rtc also tries to save the stream to its read-only
                # config file and answers 400, although the stream exists
                self._reply(400, b'read-only file system')

            def do_DELETE(self):
                q = parse_qs(urlparse(self.path).query)
                fake.calls.append(('DELETE', q['src'][0]))
                fake.streams.pop(q['src'][0], None)
                self._reply(400, b'read-only file system')

            def do_POST(self):
                fake.calls.append(('POST', self.path))
                fake.streams.clear()
                self._reply(200)

        self.server = HTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = 'http://127.0.0.1:%d' % self.server.server_port

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


class Go2rtcRegistryTest(unittest.TestCase):
    def setUp(self):
        self.fake = FakeGo2rtc()
        self.registry = go2rtc.StreamRegistry(self.fake.url)

    def tearDown(self):
        self.fake.stop()

    def test_sync_registers_missing_streams(self):
        self.registry.sync({'cam1': 'rtsp://a/stream1', 'cam2': 'rtsp://b/stream1'})
        self.assertEqual(self.fake.streams, {'cam1': 'rtsp://a/stream1', 'cam2': 'rtsp://b/stream1'})

    def test_sync_removes_streams_that_are_not_wanted(self):
        self.fake.streams['garage'] = 'rtsp://old/stream1'
        self.registry.sync({'cam1': 'rtsp://a/stream1'})
        self.assertEqual(self.fake.streams, {'cam1': 'rtsp://a/stream1'})

    def test_sync_leaves_unchanged_streams_alone(self):
        self.registry.sync({'cam1': 'rtsp://a/stream1'})
        self.fake.calls.clear()
        self.registry.sync({'cam1': 'rtsp://a/stream1'})
        self.assertNotIn('PUT', [c[0] for c in self.fake.calls])

    def test_sync_replaces_changed_stream(self):
        self.registry.sync({'cam1': 'rtsp://a/stream1'})
        self.registry.sync({'cam1': 'rtsp://new/stream1'})
        self.assertEqual(self.fake.streams, {'cam1': 'rtsp://new/stream1'})

    def test_sync_registers_again_after_go2rtc_lost_its_streams(self):
        self.registry.sync({'cam1': 'rtsp://a/stream1'})
        self.fake.streams.clear()  # go2rtc restarted
        self.registry.sync({'cam1': 'rtsp://a/stream1'})
        self.assertEqual(self.fake.streams, {'cam1': 'rtsp://a/stream1'})

    def test_restart_posts_restart(self):
        self.registry.restart()
        self.assertIn(('POST', '/api/restart'), self.fake.calls)

    def test_unreachable_go2rtc_raises(self):
        registry = go2rtc.StreamRegistry('http://127.0.0.1:9', timeout=1)
        with self.assertRaises(go2rtc.Go2rtcError):
            registry.sync({'cam1': 'rtsp://a/stream1'})


if __name__ == '__main__':
    unittest.main()
