"""Checks a camera's RTSP account without go2rtc or ffmpeg.

probe() sends one DESCRIBE for stream1 (answering a Basic or Digest
challenge), which is enough to tell "works" from "wrong account" from
"camera not reachable". is_reachable() is the cheap online check.
"""
import base64
import hashlib
import re
import socket

RTSP_PORT = 554
STREAM_PATH = 'stream1'


def is_reachable(host, port=RTSP_PORT, timeout=1.5):
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _md5(s):
    return hashlib.md5(s.encode()).hexdigest()


def _authorization(challenge, user, password, uri):
    scheme, _, params = challenge.partition(' ')
    if scheme.lower() == 'basic':
        return 'Basic ' + base64.b64encode(f'{user}:{password}'.encode()).decode()
    fields = dict(re.findall(r'(\w+)="([^"]*)"', params))
    realm, nonce = fields.get('realm', ''), fields.get('nonce', '')
    response = _md5(f'{_md5(f"{user}:{realm}:{password}")}:{nonce}:{_md5("DESCRIBE:" + uri)}')
    return (f'Digest username="{user}", realm="{realm}", nonce="{nonce}", '
            f'uri="{uri}", response="{response}"')


def _describe(conn, uri, cseq, authorization=None):
    req = f'DESCRIBE {uri} RTSP/1.0\r\nCSeq: {cseq}\r\nAccept: application/sdp\r\n'
    if authorization:
        req += f'Authorization: {authorization}\r\n'
    conn.sendall((req + '\r\n').encode())
    head = b''
    while b'\r\n\r\n' not in head:
        chunk = conn.recv(4096)
        if not chunk:
            raise OSError('connection closed')
        head += chunk
    head = head.split(b'\r\n\r\n', 1)[0].decode(errors='replace')
    status = int(head.split(' ', 2)[1])
    challenges = re.findall(r'^WWW-Authenticate:\s*(.+?)\s*$', head, re.I | re.M)
    return status, challenges


def probe(host, user, password, port=RTSP_PORT, timeout=5):
    """'ok', 'auth' (wrong camera account), 'unreachable' or 'error'."""
    uri = f'rtsp://{host}:{port}/{STREAM_PATH}'
    try:
        with socket.create_connection((host, port), timeout=timeout) as conn:
            conn.settimeout(timeout)
            status, challenges = _describe(conn, uri, 1)
            if status == 401 and challenges:
                # prefer Digest: Tapo offers it and never sends Basic in clear
                challenge = next((c for c in challenges if c.lower().startswith('digest')), challenges[0])
                status, _ = _describe(conn, uri, 2, _authorization(challenge, user, password, uri))
    except (OSError, ValueError, IndexError):
        return 'unreachable' if not is_reachable(host, port, timeout) else 'error'
    if status == 200:
        return 'ok'
    if status in (401, 403):
        return 'auth'
    return 'error'
