"""ONVIF PullPoint client (issue #17).

The answers below were taken from the garage C210 (fw 1.4.1); the camera's
address is replaced and the namespace list shortened. The notification is
the Tapo format from onvif-parsers (research #3): a camera with detection off
sends none.
Run from backend/: python -m unittest tests.test_onvif_events
"""
import base64
import hashlib
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from modules import onvif_events  # noqa: E402

NS = ('xmlns:SOAP-ENV="http://www.w3.org/2003/05/soap-envelope" xmlns:tt="http://www.onvif.org/ver10/schema" '
      'xmlns:tds="http://www.onvif.org/ver10/device/wsdl" xmlns:tev="http://www.onvif.org/ver10/events/wsdl" '
      'xmlns:wsnt="http://docs.oasis-open.org/wsn/b-2" xmlns:wsa5="http://www.w3.org/2005/08/addressing" '
      'xmlns:tns1="http://www.onvif.org/ver10/topics" xmlns:ter="http://www.onvif.org/ver10/error"')


def answer(body):
    return (f'<?xml version="1.0" encoding="UTF-8"?><SOAP-ENV:Envelope {NS}><SOAP-ENV:Header></SOAP-ENV:Header>'
            f'<SOAP-ENV:Body>{body}</SOAP-ENV:Body></SOAP-ENV:Envelope>').encode()


TIME = answer(
    '<tds:GetSystemDateAndTimeResponse><tds:SystemDateAndTime><tt:DateTimeType>NTP</tt:DateTimeType>'
    '<tt:UTCDateTime><tt:Time><tt:Hour>21</tt:Hour><tt:Minute>21</tt:Minute><tt:Second>6</tt:Second></tt:Time>'
    '<tt:Date><tt:Year>2026</tt:Year><tt:Month>12</tt:Month><tt:Day>9</tt:Day></tt:Date></tt:UTCDateTime>'
    '</tds:SystemDateAndTime></tds:GetSystemDateAndTimeResponse>')
CAPS = answer(
    '<tds:GetCapabilitiesResponse><tds:Capabilities><tt:Events>'
    '<tt:XAddr>http://192.168.0.50:2020/onvif/service</tt:XAddr>'
    '<tt:WSPullPointSupport>true</tt:WSPullPointSupport></tt:Events></tds:Capabilities>'
    '</tds:GetCapabilitiesResponse>')
CREATED = answer(
    '<tev:CreatePullPointSubscriptionResponse><tev:SubscriptionReference>'
    '<wsa5:Address>http://192.168.0.50:1024/event-1024_1024</wsa5:Address></tev:SubscriptionReference>'
    '<wsnt:CurrentTime>2026-12-09T21:21:06Z</wsnt:CurrentTime>'
    '<wsnt:TerminationTime>2026-12-09T21:31:06Z</wsnt:TerminationTime></tev:CreatePullPointSubscriptionResponse>')
NOTHING = answer(
    '<tev:PullMessagesResponse><tev:CurrentTime>2026-12-09T21:21:06Z</tev:CurrentTime>'
    '<tev:TerminationTime>2026-12-09T21:31:06Z</tev:TerminationTime></tev:PullMessagesResponse>')


def message(topic, name, value, operation='Changed'):
    return ('<wsnt:NotificationMessage>'
            f'<wsnt:Topic Dialect="http://www.onvif.org/ver10/tev/topicExpression/ConcreteSet">{topic}</wsnt:Topic>'
            f'<wsnt:Message><tt:Message UtcTime="2026-12-09T21:22:00Z" PropertyOperation="{operation}">'
            '<tt:Source><tt:SimpleItem Name="VideoSourceConfigurationToken" Value="vsconf"/></tt:Source>'
            f'<tt:Data><tt:SimpleItem Name="{name}" Value="{value}"/></tt:Data>'
            '</tt:Message></wsnt:Message></wsnt:NotificationMessage>')


def pulled(*messages):
    return answer('<tev:PullMessagesResponse><tev:CurrentTime>2026-12-09T21:22:00Z</tev:CurrentTime>'
                  '<tev:TerminationTime>2026-12-09T21:31:06Z</tev:TerminationTime>'
                  + ''.join(messages) + '</tev:PullMessagesResponse>')


MOTION = 'tns1:RuleEngine/CellMotionDetector/Motion'
PEOPLE = 'tns1:RuleEngine/PeopleDetector/People'
NOT_AUTHORIZED = answer(
    '<SOAP-ENV:Fault><SOAP-ENV:Code><SOAP-ENV:Value>SOAP-ENV:Sender</SOAP-ENV:Value>'
    '<SOAP-ENV:Subcode><SOAP-ENV:Value>ter:NotAuthorized</SOAP-ENV:Value></SOAP-ENV:Subcode></SOAP-ENV:Code>'
    '<SOAP-ENV:Reason><SOAP-ENV:Text xml:lang="en">Sender not Authorized</SOAP-ENV:Text></SOAP-ENV:Reason>'
    '</SOAP-ENV:Fault>')


class FakeCamera(onvif_events.PullPoint):
    """PullPoint with the HTTP POST answered from a script."""

    def __init__(self, answers):
        super().__init__('192.168.0.50', 'tapo', 'p<ss>')
        self.answers = list(answers)
        self.sent = []

    def _post(self, url, xml, timeout=None):
        self.sent.append((url, xml))
        reply = self.answers.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


class ParseTest(unittest.TestCase):
    def test_motion_and_people_are_motion(self):
        for topic, name in ((MOTION, 'IsMotion'), (PEOPLE, 'IsPeople')):
            notes = onvif_events.parse_notifications(onvif_events.parse(pulled(message(topic, name, 'true'))))
            self.assertEqual(notes, [(topic, {name: 'true'})])  # Source items are not data
            self.assertTrue(onvif_events.has_motion(notes))

    def test_motion_ended_or_other_topics_are_not_motion(self):
        for xml in (pulled(message(MOTION, 'IsMotion', 'false')),
                    pulled(message('tns1:RuleEngine/TamperDetector/Tamper', 'IsTamper', 'true')),
                    NOTHING):
            notes = onvif_events.parse_notifications(onvif_events.parse(xml))
            self.assertFalse(onvif_events.has_motion(notes), xml)

    def test_motion_that_started_and_ended_in_one_pull_is_motion(self):
        notes = onvif_events.parse_notifications(onvif_events.parse(
            pulled(message(MOTION, 'IsMotion', 'true'), message(MOTION, 'IsMotion', 'false'))))
        self.assertTrue(onvif_events.has_motion(notes))

    def test_motion_still_going_on_at_subscription_is_motion(self):
        # a new subscription first reports the current state; ongoing motion is real motion
        notes = onvif_events.parse_notifications(onvif_events.parse(
            pulled(message(MOTION, 'IsMotion', 'true', operation='Initialized'))))
        self.assertTrue(onvif_events.has_motion(notes))

    def test_not_authorized_fault_is_an_auth_error(self):
        with self.assertRaises(onvif_events.OnvifAuthError):
            onvif_events.parse(NOT_AUTHORIZED)

    def test_garbage_is_an_onvif_error(self):
        with self.assertRaises(onvif_events.OnvifError):
            onvif_events.parse(b'<html>busy')

    def test_password_digest(self):
        nonce = b'0123456789abcdef'
        created = '2026-12-09T21:21:06.000Z'
        header = onvif_events.security_header('tapo', 'secret', created, nonce)
        digest = base64.b64encode(hashlib.sha1(nonce + created.encode() + b'secret').digest()).decode()
        self.assertIn(f'>{digest}</wsse:Password>', header)
        self.assertIn(f'>{base64.b64encode(nonce).decode()}</wsse:Nonce>', header)
        self.assertNotIn('secret', header)

    def test_user_name_is_escaped(self):
        header = onvif_events.security_header('a<b&c', 'x', '2026-12-09T21:21:06.000Z', b'n' * 16)
        self.assertIn('<wsse:Username>a&lt;b&amp;c</wsse:Username>', header)


class PullPointTest(unittest.TestCase):
    def test_subscribe_finds_event_service_and_pull_point(self):
        camera = FakeCamera([TIME, CAPS, CREATED])
        self.assertEqual(camera.subscribe(), 'http://192.168.0.50:1024/event-1024_1024')
        urls = [url for url, _ in camera.sent]
        self.assertEqual(urls, ['http://192.168.0.50:2020/onvif/device_service',
                                'http://192.168.0.50:2020/onvif/device_service',
                                'http://192.168.0.50:2020/onvif/service'])
        self.assertNotIn('UsernameToken', camera.sent[0][1])  # the camera time needs no login
        self.assertIn('UsernameToken', camera.sent[1][1])
        self.assertIn('CreatePullPointSubscription', camera.sent[2][1])

    def test_pull_and_renew_go_to_the_pull_point(self):
        camera = FakeCamera([TIME, CAPS, CREATED, pulled(message(MOTION, 'IsMotion', 'true')), NOTHING])
        camera.subscribe()
        self.assertTrue(onvif_events.has_motion(camera.pull()))
        camera.renew()
        self.assertEqual([url for url, _ in camera.sent[3:]], ['http://192.168.0.50:1024/event-1024_1024'] * 2)
        self.assertIn('PullMessages', camera.sent[3][1])
        self.assertIn('<wsa:To>http://192.168.0.50:1024/event-1024_1024</wsa:To>', camera.sent[3][1])
        self.assertIn('Renew', camera.sent[4][1])

    def test_token_uses_camera_clock(self):
        camera = FakeCamera([TIME, CAPS, CREATED])
        camera.subscribe()
        self.assertIn('<wsu:Created>2026-12-09T21:21:0', camera.sent[1][1])

    def test_camera_without_clock_answer_still_subscribes(self):
        camera = FakeCamera([answer('<x/>'), CAPS, CREATED])
        camera.subscribe()
        self.assertEqual(camera.address, 'http://192.168.0.50:1024/event-1024_1024')

    def test_refused_account_raises_auth_error(self):
        camera = FakeCamera([TIME, NOT_AUTHORIZED])
        with self.assertRaises(onvif_events.OnvifAuthError):
            camera.subscribe()
        self.assertIsNone(camera.address)

    def test_unsubscribe_never_raises(self):
        camera = FakeCamera([TIME, CAPS, CREATED, ConnectionError('gone')])
        camera.subscribe()
        camera.unsubscribe()
        self.assertIsNone(camera.address)


if __name__ == '__main__':
    unittest.main()
