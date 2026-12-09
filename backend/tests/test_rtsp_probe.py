"""RTSP connection test ("Otestovat" in Setting) against a fake camera.

Run from backend/: python -m unittest tests.test_rtsp_probe
"""
import hashlib
import re
import socket
import threading
import unittest

from modules import rtsp_probe

USER, PASSWORD, REALM, NONCE = 'cam', 'p@ss word', 'Tapo', 'abc123'


def _md5(s):
    return hashlib.md5(s.encode()).hexdigest()


class FakeCamera:
    """Answers DESCRIBE like a Tapo: 401 Digest challenge, then 200."""

    def __init__(self, scheme='Digest'):
        self.scheme = scheme
        self.sock = socket.socket()
        self.sock.bind(('127.0.0.1', 0))
        self.sock.listen(5)
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _ok(self, req):
        auth = re.search(r'Authorization: (.*)\r\n', req)
        if not auth:
            return False
        auth = auth.group(1)
        if self.scheme == 'Basic':
            import base64
            return auth == 'Basic ' + base64.b64encode(f'{USER}:{PASSWORD}'.encode()).decode()
        uri = re.search(r'uri="([^"]*)"', auth).group(1)
        expected = _md5(f'{_md5(f"{USER}:{REALM}:{PASSWORD}")}:{NONCE}:{_md5("DESCRIBE:" + uri)}')
        return f'response="{expected}"' in auth and f'username="{USER}"' in auth

    def _serve(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            with conn:
                buf = b''
                while True:
                    try:
                        data = conn.recv(4096)
                    except OSError:
                        break
                    if not data:
                        break
                    buf += data
                    while b'\r\n\r\n' in buf:
                        req, buf = buf.split(b'\r\n\r\n', 1)
                        req = req.decode() + '\r\n'
                        cseq = re.search(r'CSeq: (\d+)', req).group(1)
                        if self._ok(req):
                            resp = f'RTSP/1.0 200 OK\r\nCSeq: {cseq}\r\nContent-Length: 0\r\n\r\n'
                        else:
                            challenge = (f'Digest realm="{REALM}", nonce="{NONCE}"'
                                         if self.scheme == 'Digest' else f'Basic realm="{REALM}"')
                            resp = (f'RTSP/1.0 401 Unauthorized\r\nCSeq: {cseq}\r\n'
                                    f'WWW-Authenticate: {challenge}\r\n\r\n')
                        conn.sendall(resp.encode())

    def stop(self):
        self.sock.close()


class RtspProbeTest(unittest.TestCase):
    def test_right_credentials_digest(self):
        cam = FakeCamera()
        self.addCleanup(cam.stop)
        result = rtsp_probe.probe('127.0.0.1', USER, PASSWORD, port=cam.port, timeout=2)
        self.assertEqual(result, 'ok')

    def test_right_credentials_basic(self):
        cam = FakeCamera('Basic')
        self.addCleanup(cam.stop)
        result = rtsp_probe.probe('127.0.0.1', USER, PASSWORD, port=cam.port, timeout=2)
        self.assertEqual(result, 'ok')

    def test_wrong_password(self):
        cam = FakeCamera()
        self.addCleanup(cam.stop)
        result = rtsp_probe.probe('127.0.0.1', USER, 'wrong', port=cam.port, timeout=2)
        self.assertEqual(result, 'auth')

    def test_nothing_listening(self):
        s = socket.socket()
        s.bind(('127.0.0.1', 0))
        port = s.getsockname()[1]
        s.close()
        result = rtsp_probe.probe('127.0.0.1', USER, PASSWORD, port=port, timeout=1)
        self.assertEqual(result, 'unreachable')

    def test_is_reachable(self):
        cam = FakeCamera()
        self.addCleanup(cam.stop)
        self.assertTrue(rtsp_probe.is_reachable('127.0.0.1', port=cam.port, timeout=1))
        cam.stop()
        self.assertFalse(rtsp_probe.is_reachable('127.0.0.1', port=cam.port, timeout=1))


if __name__ == '__main__':
    unittest.main()
