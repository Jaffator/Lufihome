"""Minimal ONVIF PullPoint client for camera motion events (issue #17, research #3).

Tapo cameras publish motion as ONVIF events on port 2020 under the camera
account (the same one as RTSP). The usual library, onvif-zeep-async, needs
Python 3.10+ and asyncio; the Pi has 3.9 and LufiHome runs on gevent. So
this speaks the four SOAP calls it needs by hand over urllib, which gevent
makes cooperative: GetCapabilities (where the event service is),
CreatePullPointSubscription, PullMessages (a long poll) and Renew.

Authentication is WS-UsernameToken with a password digest; its Created time
is corrected by the camera's clock offset (GetSystemDateAndTime needs no
login), as cameras refuse tokens far from their own time.
"""
import base64
import hashlib
import os
import socket
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

PORT = 2020
DEVICE_PATH = '/onvif/device_service'
PULL_SECONDS = 30  # long poll; the camera answers at once when something happens
TERMINATION_SECONDS = 600
HTTP_TIMEOUT = PULL_SECONDS + 15

# topics whose IsMotion / IsPeople = true count as motion ("jakýkoli pohyb", #8)
MOTION_ITEMS = ('IsMotion', 'IsPeople')

_NS = {
    'tds': 'http://www.onvif.org/ver10/device/wsdl',
    'tev': 'http://www.onvif.org/ver10/events/wsdl',
    'wsnt': 'http://docs.oasis-open.org/wsn/b-2',
    'wsa': 'http://www.w3.org/2005/08/addressing',
}
_WSSE = 'http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-secext-1.0.xsd'
_WSU = 'http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-wssecurity-utility-1.0.xsd'
_DIGEST = 'http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-username-token-profile-1.0#PasswordDigest'
_NONCE = 'http://docs.oasis-open.org/wss/2004/01/oasis-200401-wss-soap-message-security-1.0#Base64Binary'

ACTION_PULL = 'http://www.onvif.org/ver10/events/wsdl/PullPointSubscription/PullMessagesRequest'
ACTION_CREATE = 'http://www.onvif.org/ver10/events/wsdl/EventPortType/CreatePullPointSubscriptionRequest'
ACTION_RENEW = 'http://docs.oasis-open.org/wsn/bw-2/SubscriptionManager/RenewRequest'
ACTION_UNSUBSCRIBE = 'http://docs.oasis-open.org/wsn/bw-2/SubscriptionManager/UnsubscribeRequest'


class OnvifError(Exception):
    """The camera answered with a SOAP fault or something unexpected."""


class OnvifAuthError(OnvifError):
    """The camera refused the camera account."""


# ---------------- messages ----------------

def _esc(text):
    return (str(text).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
            .replace('"', '&quot;'))


def security_header(user, password, created, nonce):
    """WS-UsernameToken; digest = base64(sha1(nonce + created + password))."""
    digest = base64.b64encode(hashlib.sha1(nonce + created.encode() + password.encode()).digest()).decode()
    return (f'<wsse:Security xmlns:wsse="{_WSSE}" xmlns:wsu="{_WSU}" s:mustUnderstand="1">'
            f'<wsse:UsernameToken><wsse:Username>{_esc(user)}</wsse:Username>'
            f'<wsse:Password Type="{_DIGEST}">{digest}</wsse:Password>'
            f'<wsse:Nonce EncodingType="{_NONCE}">{base64.b64encode(nonce).decode()}</wsse:Nonce>'
            f'<wsu:Created>{created}</wsu:Created></wsse:UsernameToken></wsse:Security>')


def envelope(body, security='', action=None, to=None):
    addressing = ''
    if action:
        addressing += f'<wsa:Action>{_esc(action)}</wsa:Action>'
    if to:
        addressing += f'<wsa:To>{_esc(to)}</wsa:To>'
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            '<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"'
            f' xmlns:wsa="{_NS["wsa"]}" xmlns:tds="{_NS["tds"]}" xmlns:tev="{_NS["tev"]}"'
            f' xmlns:wsnt="{_NS["wsnt"]}">'
            f'<s:Header>{security}{addressing}</s:Header><s:Body>{body}</s:Body></s:Envelope>')


# ---------------- answers ----------------

def _local(tag):
    return tag.rsplit('}', 1)[-1]


def _find(root, name):
    for el in root.iter():
        if _local(el.tag) == name:
            return el
    return None


def _findall(root, name):
    return [el for el in root.iter() if _local(el.tag) == name]


def parse(xml):
    """The answer as an Element; a SOAP fault raises OnvifError / OnvifAuthError."""
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as err:
        raise OnvifError(f'not XML: {err}') from err
    fault = _find(root, 'Fault')
    if fault is not None:
        codes = ' '.join(el.text or '' for el in _findall(fault, 'Value'))
        reason = ' '.join((el.text or '').strip() for el in _findall(fault, 'Text'))
        text = f'{codes} {reason}'.strip()
        if 'NotAuthorized' in codes or 'FailedAuthentication' in codes or 'not authorized' in text.lower():
            raise OnvifAuthError(text)
        raise OnvifError(text or 'SOAP fault')
    return root


def parse_camera_time(root):
    """UTC time from GetSystemDateAndTimeResponse, or None."""
    utc = _find(root, 'UTCDateTime')
    if utc is None:
        return None
    try:
        values = {k: int(_find(utc, k).text) for k in ('Year', 'Month', 'Day', 'Hour', 'Minute', 'Second')}
    except (AttributeError, TypeError, ValueError):
        return None
    return datetime(values['Year'], values['Month'], values['Day'], values['Hour'], values['Minute'],
                    values['Second'], tzinfo=timezone.utc)


def parse_events_address(root):
    """Event service XAddr from GetCapabilitiesResponse."""
    events = _find(root, 'Events')
    xaddr = _find(events, 'XAddr') if events is not None else None
    if xaddr is None or not (xaddr.text or '').strip():
        raise OnvifError('the camera has no ONVIF event service')
    return xaddr.text.strip()


def parse_subscription_address(root):
    reference = _find(root, 'SubscriptionReference')
    address = _find(reference, 'Address') if reference is not None else None
    if address is None or not (address.text or '').strip():
        raise OnvifError('no pull-point address in CreatePullPointSubscriptionResponse')
    return address.text.strip()


def parse_notifications(root):
    """[(topic, {item name: value})] from a PullMessagesResponse."""
    result = []
    for message in _findall(root, 'NotificationMessage'):
        topic = _find(message, 'Topic')
        data = _find(message, 'Data')
        items = {}
        if data is not None:
            for item in _findall(data, 'SimpleItem'):
                items[item.get('Name')] = item.get('Value')
        result.append(((topic.text or '').strip() if topic is not None else '', items))
    return result


def has_motion(notifications):
    """True when any MOTION_ITEMS item is true: motion started (it may have ended since)."""
    return any(str(items.get(name, '')).strip().lower() in ('true', '1')
               for _, items in notifications for name in MOTION_ITEMS)


# ---------------- the camera ----------------

class PullPoint:
    """One pull-point subscription on one camera. Not thread-safe: one user."""

    def __init__(self, host, user, password, port=PORT):
        self.host = host
        self.user = user
        self.password = password
        self.device_url = f'http://{host}:{port}{DEVICE_PATH}'
        self.address = None
        self.offset = timedelta(0)

    # ---- transport (tests replace _post) ----
    def _post(self, url, xml, timeout=HTTP_TIMEOUT):
        request = urllib.request.Request(url, data=xml.encode('utf-8'), method='POST',
                                         headers={'Content-Type': 'application/soap+xml; charset=utf-8'})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read()
        except urllib.error.HTTPError as err:
            body = err.read() or b''
            if err.code == 401:
                raise OnvifAuthError(f'HTTP 401 from {url}') from err
            if body:
                return body  # SOAP faults come with HTTP 400/500
            raise OnvifError(f'HTTP {err.code} from {url}') from err
        except socket.timeout as err:
            raise TimeoutError(f'{url} did not answer in {timeout} s') from err
        except (urllib.error.URLError, OSError) as err:
            raise ConnectionError(f'{url} not reachable: {err}') from err

    def _security(self):
        created = (datetime.now(timezone.utc) + self.offset).strftime('%Y-%m-%dT%H:%M:%S.000Z')
        return security_header(self.user, self.password, created, os.urandom(16))

    def _call(self, url, body, action=None, to=None, auth=True, timeout=HTTP_TIMEOUT):
        xml = envelope(body, self._security() if auth else '', action, to)
        return parse(self._post(url, xml, timeout))

    # ---- calls ----
    def sync_clock(self):
        root = self._call(self.device_url, '<tds:GetSystemDateAndTime/>', auth=False, timeout=10)
        camera = parse_camera_time(root)
        if camera is not None:
            self.offset = camera - datetime.now(timezone.utc)

    def subscribe(self):
        """Find the event service and create a pull point; raises on failure."""
        self.address = None
        try:
            self.sync_clock()
        except OnvifError:
            pass  # no camera time: use ours
        caps = self._call(self.device_url,
                          '<tds:GetCapabilities><tds:Category>Events</tds:Category></tds:GetCapabilities>',
                          timeout=10)
        events_url = parse_events_address(caps)
        root = self._call(events_url,
                          '<tev:CreatePullPointSubscription>'
                          f'<tev:InitialTerminationTime>PT{TERMINATION_SECONDS}S</tev:InitialTerminationTime>'
                          '</tev:CreatePullPointSubscription>',
                          action=ACTION_CREATE, to=events_url, timeout=10)
        self.address = parse_subscription_address(root)
        return self.address

    def pull(self):
        """Wait up to PULL_SECONDS for events; [(topic, items)]."""
        root = self._call(self.address,
                          f'<tev:PullMessages><tev:Timeout>PT{PULL_SECONDS}S</tev:Timeout>'
                          '<tev:MessageLimit>20</tev:MessageLimit></tev:PullMessages>',
                          action=ACTION_PULL, to=self.address)
        return parse_notifications(root)

    def renew(self):
        self._call(self.address,
                   f'<wsnt:Renew><wsnt:TerminationTime>PT{TERMINATION_SECONDS}S</wsnt:TerminationTime></wsnt:Renew>',
                   action=ACTION_RENEW, to=self.address, timeout=10)

    def unsubscribe(self):
        """Best effort: the camera drops it on its own after TERMINATION_SECONDS anyway."""
        if not self.address:
            return
        try:
            self._call(self.address, '<wsnt:Unsubscribe/>', action=ACTION_UNSUBSCRIBE, to=self.address, timeout=5)
        except Exception:
            pass
        self.address = None

