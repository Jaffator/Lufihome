"""Client for the go2rtc API on localhost: keeps its streams in step with the DB.

go2rtc listens on 127.0.0.1 only and trusts every request from there, so
only Flask talks to it. Streams live in go2rtc's memory: its config file is
read-only, so go2rtc answers PUT/DELETE with an error although the change took
effect. That is why every change is verified by listing the streams again.
"""
import json
from urllib import error, request
from urllib.parse import urlencode

DEFAULT_URL = 'http://127.0.0.1:1984'


class Go2rtcError(Exception):
    pass


class StreamRegistry:
    def __init__(self, base_url=DEFAULT_URL, timeout=5):
        self.base_url = base_url.rstrip('/')
        self.timeout = timeout
        self._registered = {}  # name -> src last sent to go2rtc

    def _call(self, method, path, params=None):
        url = self.base_url + path
        if params:
            url += '?' + urlencode(params)
        req = request.Request(url, method=method)
        try:
            with request.urlopen(req, timeout=self.timeout) as resp:
                return resp.read()
        except error.HTTPError as err:
            # see module docstring: PUT/DELETE fail on the read-only config
            return err.read()
        except (error.URLError, OSError) as err:
            raise Go2rtcError(f'go2rtc not reachable: {err}') from err

    def list_streams(self):
        """Names of the streams go2rtc has now."""
        body = self._call('GET', '/api/streams')
        try:
            return set(json.loads(body or b'{}') or {})
        except ValueError as err:
            raise Go2rtcError('go2rtc returned invalid JSON') from err

    def sync(self, wanted):
        """Make go2rtc have exactly the streams in wanted ({name: src})."""
        present = self.list_streams()
        for name in present - set(wanted):
            self._call('DELETE', '/api/streams', {'src': name})
            self._registered.pop(name, None)
        for name, src in wanted.items():
            if name not in present or self._registered.get(name) != src:
                self._call('PUT', '/api/streams', {'name': name, 'src': src})
                self._registered[name] = src
        now = self.list_streams()
        if now != set(wanted):
            self._registered.clear()
            raise Go2rtcError(
                f'go2rtc streams differ: missing {sorted(set(wanted) - now)}, '
                f'extra {sorted(now - set(wanted))}')

    def restart(self):
        """Restart go2rtc, which closes every open stream (log out everywhere).

        The streams are gone afterwards; the next sync() registers them again.
        """
        self._call('POST', '/api/restart')
        self._registered.clear()
