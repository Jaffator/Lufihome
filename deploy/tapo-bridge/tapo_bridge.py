"""Tapo bridge: turns a camera's own alarm on and off for LufiHome (issue #23).

Newer Tapo firmware offers only the TPAP (SPAKE2+) login. Only recent pytapo
can do it, and that needs python-kasa and Python 3.11+, which the Pi's own
Python 3.9 cannot run. So this runs in its own container, next to LufiHome:

    POST /arm     {"host": "192.168.1.106", "password": "<TP-Link cloud password>"}
    POST /disarm  (same body)
    GET  /health

200 {"ok": true} when done; 502 {"error": "...", "auth": true|false} when the
camera failed (auth = it refused the login); 400 for a bad request. It listens
on 127.0.0.1 only and keeps no password on disk: LufiHome holds it in its DB
and sends it with every request. Requests are handled one at a time, and a
logged-in session is kept per camera until a call fails.

Only the standard library and pytapo; run: python tapo_bridge.py [port]
"""
import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

CAMERA_ADMIN = 'admin'  # pytapo logs in as admin with the TP-Link cloud password
DEFAULT_PORT = 8765
MAX_BODY = 4096


def is_auth_error(err):
    """pytapo's 'Invalid authentication data' / 'Temporary Suspension', or a TPAP
    login the camera refused (-40404: too many tries, logins suspended)."""
    text = str(err).lower()
    return 'authentication' in text or 'suspension' in text or '-40404' in text


def connect_pytapo(host, cloud_password):
    from pytapo import Tapo  # imported late: tests run without pytapo
    return Tapo(host, CAMERA_ADMIN, cloud_password, cloud_password)


def max_alarm_duration(config):
    """Longest alarm duration the camera offers, found in getAlarmConfig().

    Looks for a list or {min, max} range under a key containing "duration".
    None when the camera reports only its current value: keep its own setting.
    """
    found = []

    def number(v):
        try:
            return int(v)
        except (TypeError, ValueError):
            return None

    def walk(node):
        if isinstance(node, dict):
            for key, value in node.items():
                if 'duration' in str(key).lower():
                    if isinstance(value, (list, tuple)):
                        found.extend(n for n in map(number, value) if n is not None)
                    elif isinstance(value, dict) and number(value.get('max')) is not None:
                        found.append(number(value['max']))
                walk(value)
        elif isinstance(node, (list, tuple)):
            for item in node:
                walk(item)

    walk(config)
    return max(found) if found else None


def is_unsupported(err):
    """The camera does not know the method (-40106) or the action (-40210)."""
    text = str(err)
    return '-40106' in text or '-40210' in text


class TapoController:
    """Turns the camera's own alarm on and off through pytapo.

    Newer firmware (TPAP, e.g. C210 3.0 fw 1.4.1) takes only the named "alert"
    methods (getAlertConfig / setAlertConfig) and refuses pytapo's generic
    get / set / do on msg_alarm with -40209; older firmware may lack the named
    ones, so pytapo's own setAlarm is the fallback. connect() makes the
    pytapo.Tapo session on first use.
    """

    def __init__(self, connect):
        self._connect = connect
        self._tapo = None

    @property
    def tapo(self):
        if self._tapo is None:
            self._tapo = self._connect()
        return self._tapo

    def arm(self):
        tapo = self.tapo
        tapo.setMotionDetection(True)
        tapo.setPersonDetection(True)
        self._set_alert(True, max_alarm_duration(self._alert_config()))

    def disarm(self):
        """Alarm off first (that ends a siren), then detection; try every step."""
        tapo = self.tapo
        errors = []
        for step in (lambda: self._set_alert(False, None),
                     self._stop_siren,
                     lambda: tapo.setMotionDetection(False),
                     lambda: tapo.setPersonDetection(False)):
            try:
                step()
            except Exception as err:
                if is_auth_error(err):
                    raise  # every further step would log in again
                errors.append(err)
        if errors:
            raise errors[0]

    def _alert_config(self):
        """The alarm settings with what the camera offers; None if it will not say."""
        for read in (lambda: self.tapo.executeFunction('getAlertConfig', {
                         'msg_alarm': {'name': ['chn1_msg_alarm_info', 'capability']}}),
                     self.tapo.getAlarmConfig):
            try:
                return read()
            except Exception as err:
                if is_auth_error(err):
                    raise
        return None

    def _set_alert(self, enabled, duration):
        info = {'enabled': 'on' if enabled else 'off'}
        if enabled:
            info['alarm_mode'] = ['sound']
            if duration is not None:
                info['alarm_duration'] = str(duration)
        try:
            self.tapo.executeFunction('setAlertConfig', {'msg_alarm': {'chn1_msg_alarm_info': info}})
        except Exception as err:
            if not is_unsupported(err):
                raise
            options = {'soundEnabled': True, 'lightEnabled': False}
            if duration is not None:
                options['alarmDuration'] = duration
            self.tapo.setAlarm(enabled, **options)

    def _stop_siren(self):
        """Silence a manually started siren, where the camera lets us at all.

        Newer firmware refuses every manual siren call (-40209), so a refusal
        here is not an error: turning the alarm off is what ends its siren.
        """
        for stop in (lambda: self.tapo.executeFunction('stopManualAlarm', {
                         'msg_alarm': {'manual_msg_alarm': {'action': 'stop'}}}),
                     self.tapo.stopManualAlarm):
            try:
                stop()
                return
            except Exception as err:
                if is_auth_error(err):
                    raise


class Bridge:
    """One controller per camera host, made again after a failed call."""

    def __init__(self, connect=connect_pytapo):
        self._connect = connect
        self._controllers = {}  # host -> (cloud password, TapoController)
        self._lock = threading.Lock()

    def run(self, action, host, password):
        with self._lock:
            cached = self._controllers.get(host)
            if cached and cached[0] == password:
                controller = cached[1]
            else:
                controller = TapoController(lambda: self._connect(host, password))
                self._controllers[host] = (password, controller)
            try:
                getattr(controller, action)()
            except BaseException:
                self._controllers.pop(host, None)  # log in again next time
                raise


def make_handler(bridge):
    class Handler(BaseHTTPRequestHandler):
        server_version = 'TapoBridge'
        timeout = 10  # a client that stalls mid-request must not block the bridge

        def do_GET(self):
            if self.path == '/health':
                self._reply(200, {'ok': True})
            else:
                self._reply(404, {'error': 'not found'})

        def do_POST(self):
            action = self.path.strip('/')
            if action not in ('arm', 'disarm'):
                return self._reply(404, {'error': 'not found'})
            try:
                length = int(self.headers.get('Content-Length') or 0)
                if not 0 < length <= MAX_BODY:
                    raise ValueError('bad length')
                body = json.loads(self.rfile.read(length))
                host, password = body['host'], body['password']
                if not (isinstance(host, str) and host and isinstance(password, str) and password):
                    raise ValueError('host and password must be non-empty strings')
            except (ValueError, KeyError, TypeError) as err:
                return self._reply(400, {'error': f'bad request: {err}'})
            try:
                bridge.run(action, host, password)
            except Exception as err:
                auth = is_auth_error(err)
                print(f'{host}: {action} failed: {err!r}', flush=True)
                return self._reply(502, {'error': str(err) or repr(err), 'auth': auth})
            print(f'{host}: {action} done', flush=True)
            self._reply(200, {'ok': True})

        def _reply(self, status, payload):
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass  # one line per call is printed above, without the body

    return Handler


def make_server(port, bridge=None):
    """HTTPServer on 127.0.0.1 (port 0 = any free port); handles one request at a time."""
    return HTTPServer(('127.0.0.1', port), make_handler(bridge or Bridge()))


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get('TAPO_BRIDGE_PORT', DEFAULT_PORT))
    server = make_server(port)
    print(f'Tapo bridge listening on 127.0.0.1:{port}', flush=True)
    server.serve_forever()


if __name__ == '__main__':
    main()
