"""One log of all events, the alarm detail and the snapshot files (issue #19).

Reuses the fakes of test_cameras_api and test_snapshots.
Run from backend/: python -m unittest tests.test_events_api
"""
import os
import uuid
from datetime import datetime
from unittest import mock

from flask_jwt_extended import create_access_token

from tests.test_cameras_api import DB, CamerasApiBase, SocketIO_events, _query, events
from tests.test_snapshots import JPEG, T0, SnapshotBase

from modules import AlarmFunctions, camera_alarm, event_log, snapshots  # AlarmFunctions is a mock


def install_log_queries():
    """AlarmEventLog read side, on top of insert_Event."""
    def log(start, end, alarmsOnly):
        rows = [dict(e) for e in DB['events']
                if start <= e['TimeStamp'] <= end and (not alarmsOnly or e['Type'] == 'alarm')]
        for row in rows:
            taken = sorted((s for s in DB['snapshots'] if s['AlarmEventLogId'] == row['AlarmEventID'] and s['Path']),
                           key=lambda s: (s['Seq'], s['CameraId']))
            row['Snapshots'] = len(taken)
            row['FirstSnapshot'] = taken[0]['Id'] if taken else None
        return sorted(rows, key=lambda e: e['TimeStamp'], reverse=True)

    _query.get_EventLog = log
    _query.get_Event = lambda eventID: next((dict(e) for e in DB['events'] if e['AlarmEventID'] == eventID), None)

    def snaps(eventID):
        rows = [dict(s) for s in DB['snapshots'] if s['AlarmEventLogId'] == eventID]
        for row in rows:
            row['CameraName'] = DB['cameras'].get(row['CameraId'], {}).get('Name')
        return rows

    _query.get_AlarmSnapshots = snaps


def alarm(when, areaName='Garáž', sensorName='Dveře', cameraID=None):
    eventID = _query.insert_Event('alarm', areaName, sensorName, cameraID, None, None)
    DB['events'][-1]['TimeStamp'] = when
    return eventID


class EventLogTest(CamerasApiBase):
    def setUp(self):
        super().setUp()
        for name in ('broadcast_updatedAlarmEvent', 'broadcast_updatedAreas'):
            p = mock.patch.object(SocketIO_events, name, create=True)
            p.start()
            self.addCleanup(p.stop)
        DB['users']['pepa'] = {'UserID': 2, 'UserName': 'pepa', 'AccountType': 'user'}

    def test_record(self):
        eventID = event_log.record('camera_guard', sensorName='Garáž', cameraID=7, userName='jarda', detail='on')
        self.assertEqual(events(), [('camera_guard', 'Garáž', 7, 'jarda', 'on')])
        self.assertEqual(eventID, DB['events'][0]['AlarmEventID'])

    def test_alerts_are_unread_for_every_user(self):
        eventID = event_log.record('camera_offline', sensorName='Garáž', cameraID=7)
        self.assertEqual(sorted(DB['unread']), [('jarda', 'alarm', eventID), ('pepa', 'alarm', eventID)])
        SocketIO_events.broadcast_updatedAlarmEvent.assert_called()

    def test_info_is_not_unread(self):
        event_log.record('camera_guard', sensorName='Garáž', cameraID=7, userName='jarda', detail='off')
        event_log.record('armed', areaName='Celý dům', userName='jarda')
        self.assertEqual(DB['unread'], [])

    def test_never_raises(self):
        with mock.patch.object(_query, 'insert_Event', side_effect=RuntimeError('db down')):
            self.assertIsNone(event_log.record('armed', areaName='Garáž'))

    def test_arming_the_whole_house_names_who(self):
        before = {a: 'unsecured' for a in DB['areas']}
        for area in DB['areas'].values():
            area['Status'] = 'secured'
        event_log.zones_changed(before, 'jarda')
        self.assertEqual([(e['Type'], e['AreaName'], e['UserName']) for e in DB['events']],
                         [('armed', 'Celý dům', 'jarda')])

    def test_disarming_one_zone_names_it(self):
        DB['areas'][1]['Status'] = DB['areas'][2]['Status'] = 'secured'
        before = {a['AreaID']: a['Status'] for a in DB['areas'].values()}
        DB['areas'][2]['Status'] = 'unsecured'
        event_log.zones_changed(before)
        self.assertEqual([(e['Type'], e['AreaName'], e['UserName']) for e in DB['events']],
                         [('disarmed', 'Zóna 2', None)])

    def test_an_alarm_is_no_arming(self):
        DB['areas'][2]['Status'] = 'secured'
        before = {a['AreaID']: a['Status'] for a in DB['areas'].values()}
        DB['areas'][2]['Status'] = 'alert'
        event_log.zones_changed(before, 'jarda')
        event_log.zones_changed(None, 'jarda')
        self.assertEqual(DB['events'], [])

    def test_arming_from_the_app_is_logged_with_the_user(self):
        r = self.post('/api/updateAreas', [dict(a, Switch=True) for a in DB['areas'].values()])
        self.assertEqual(r.status_code, 200)
        self.assertEqual(events('armed'), [('armed', None, None, 'jarda', None)])
        self.assertEqual(DB['events'][0]['AreaName'], 'Celý dům')

    def test_disarm_button_passes_the_user(self):
        AlarmFunctions.reset_mock()
        self.post('/api/disarm')
        AlarmFunctions.unsecure_all_house.assert_called_once_with('jarda')


class EventsApiTest(SnapshotBase):
    def setUp(self):
        super().setUp()
        install_log_queries()

    def log(self, filter=None, start='2026-12-10', end='2026-12-10'):
        url = f'/api/events?from={start}&to={end}' + (f'&filter={filter}' if filter else '')
        return self.get(url)

    def test_alarms_by_default_with_their_snapshots(self):
        cid = self.camera_in(3)
        eventID = alarm(T0, cameraID=cid)
        _query.insert_Event('camera_guard', None, 'Garáž', cid, 'jarda', 'on')
        DB['events'][-1]['TimeStamp'] = T0
        snapshots.capture_alarm(eventID, 3, lambda link: None)
        r = self.log()
        self.assertEqual(r.status_code, 200, r.get_json())
        rows = r.get_json()
        self.assertEqual([row['Type'] for row in rows], ['alarm'])
        self.assertEqual(rows[0]['Snapshots'], 3)
        first = next(s for s in DB['snapshots'] if s['Seq'] == 1)
        self.assertEqual(rows[0]['FirstSnapshot'], first['Id'])

    def test_all_events(self):
        alarm(T0)
        _query.insert_Event('armed', 'Celý dům', None, None, 'jarda', None)
        DB['events'][-1]['TimeStamp'] = T0
        self.assertEqual(sorted(row['Type'] for row in self.log('all').get_json()), ['alarm', 'armed'])

    def test_dates_are_whole_days(self):
        alarm(datetime(2026, 12, 9, 23, 59, 59))
        alarm(datetime(2026, 12, 11, 0, 0, 0))
        alarm(datetime(2026, 12, 10, 0, 0, 0))
        self.assertEqual(len(self.log().get_json()), 1)

    def test_bad_input_is_refused(self):
        self.assertEqual(self.log(start='yesterday').status_code, 400)
        self.assertEqual(self.log(filter='secret').status_code, 400)

    def test_needs_login(self):
        self.assertEqual(self.client.get('/api/events?from=2026-12-10&to=2026-12-10').status_code, 401)

    # ---------------- alarm detail ----------------
    def test_alarm_detail_with_snapshots_by_camera_and_the_missing_ones(self):
        a = self.camera_in(3, 'Garáž')
        b = self.camera_in(3, 'Dvůr')
        self.broken.add(DB['cameras'][b]['StreamID'])
        eventID = alarm(T0, sensorName='Garáž – pohyb', cameraID=a)
        snapshots.capture_alarm(eventID, 3, lambda link: None)
        r = self.get(f'/api/events/alarm/{eventID}')
        self.assertEqual(r.status_code, 200, r.get_json())
        body = r.get_json()
        self.assertEqual((body['event']['AreaName'], body['event']['SensorName']), ('Garáž', 'Garáž – pohyb'))
        self.assertEqual([c['Name'] for c in body['cameras']], ['Garáž', 'Dvůr'])
        self.assertEqual([s['Seq'] for s in body['cameras'][0]['snapshots']], [1, 2, 3])
        self.assertTrue(all(s['Id'] for s in body['cameras'][0]['snapshots']))
        self.assertEqual([s['Id'] for s in body['cameras'][1]['snapshots']], [None, None, None])

    def test_alarm_without_snapshots(self):
        eventID = alarm(T0)
        body = self.get(f'/api/events/alarm/{eventID}').get_json()
        self.assertEqual(body['cameras'], [])

    def test_unknown_or_not_an_alarm(self):
        self.assertEqual(self.get('/api/events/alarm/999').status_code, 404)
        eventID = _query.insert_Event('armed', 'Celý dům', None, None, 'jarda', None)
        self.assertEqual(self.get(f'/api/events/alarm/{eventID}').status_code, 404)

    # ---------------- snapshot files ----------------
    def snapshot(self):
        self.camera_in(3)
        snapshots.capture_alarm(alarm(T0), 3, lambda link: None)
        return next(s for s in DB['snapshots'] if s['Seq'] == 1)['Id']

    def test_logged_in_gets_the_jpeg(self):
        sid = self.snapshot()
        r = self.get(f'/api/snapshots/{sid}')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data, JPEG)
        self.assertEqual(r.mimetype, 'image/jpeg')
        self.assertIn('private', r.headers['Cache-Control'])

    def test_without_login_nothing(self):
        sid = self.snapshot()
        self.assertEqual(self.client.get(f'/api/snapshots/{sid}').status_code, 401)

    def test_signed_link_works_without_login_for_two_hours(self):
        sid = self.snapshot()
        link = snapshots.signed_url(sid)
        self.assertEqual(self.client.get(link).status_code, 200)
        with mock.patch.object(snapshots, '_now', lambda: datetime.now().replace(year=2100)):
            self.assertEqual(self.client.get(link).status_code, 401)

    def test_signed_link_beats_an_expired_login_cookie(self):
        sid = self.snapshot()
        self.client.set_cookie('access_token_cookie', 'expired.or.garbage', domain='localhost')
        self.assertEqual(self.client.get(snapshots.signed_url(sid)).status_code, 200)

    def test_link_signed_for_another_snapshot_is_refused(self):
        sid = self.snapshot()
        other = snapshots.signed_url(str(uuid.uuid4()))
        self.assertEqual(self.client.get(f'/api/snapshots/{sid}?' + other.split('?')[1]).status_code, 401)

    def test_nginx_sends_the_file(self):
        sid = self.snapshot()
        with mock.patch.dict(os.environ, {'SNAPSHOT_ACCEL_PREFIX': '/_snapshots/'}):
            r = self.get(f'/api/snapshots/{sid}')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.headers['X-Accel-Redirect'], '/_snapshots/2026/12/%s' % os.path.basename(
            next(s for s in DB['snapshots'] if s['Id'] == sid)['Path']))
        self.assertEqual(r.data, b'')

    def test_unknown_failed_or_malformed(self):
        self.assertEqual(self.get(f'/api/snapshots/{uuid.uuid4()}').status_code, 404)
        self.assertEqual(self.get('/api/snapshots/42').status_code, 404)
        cid = self.camera_in(3, 'Dvůr')
        self.broken.add(DB['cameras'][cid]['StreamID'])
        snapshots.capture_alarm(alarm(T0), 3, lambda link: None)
        failed = next(s for s in DB['snapshots'] if s['Path'] is None)['Id']
        self.assertEqual(self.get(f'/api/snapshots/{failed}').status_code, 404)


class RetentionSettingTest(CamerasApiBase):
    def setUp(self):
        super().setUp()
        DB['settings'].update(AlertTime='60', ArmTime='30')

    def test_read_and_save(self):
        self.assertEqual(self.get('/api/getAlarmSetting').get_json()['snapshotdays'], 90)  # default
        r = self.post('/api/updateAlarmSetting', {'armtime': 30, 'alerttime': 60, 'snapshotdays': 30})
        self.assertIs(r.get_json(), True)
        self.assertEqual(self.get('/api/getAlarmSetting').get_json()['snapshotdays'], 30)

    def test_nonsense_is_refused(self):
        for bad in (-1, 'abc', 100000):
            r = self.post('/api/updateAlarmSetting', {'armtime': 30, 'alerttime': 60, 'snapshotdays': bad})
            self.assertIsNot(r.get_json(), True)
        self.assertNotIn('SnapshotRetentionDays', DB['settings'])


class AlarmSnapshotsTest(SnapshotBase):
    """LoopAlarmEvent.alert (real) takes the snapshots and notifies with the first."""

    def setUp(self):
        super().setUp()
        from tests.test_push_api import LoopAlarmEvent
        self.alert = LoopAlarmEvent.alert
        _query.get_AreaName_byID = lambda aid: [{'AreaName': DB['areas'][aid]['AreaName']}]
        _query.get_sensor_name_by_id = lambda sid: DB['sensors'][sid]['Name']
        _query.set_Actual_areaStatus = lambda aid, status: DB['areas'][aid].update(Status=status)
        _query.set_Alert_Log = lambda sid, aid, cameraID=None: _query.insert_Event(
            'alarm', DB['areas'][aid]['AreaName'], DB['sensors'][sid]['Name'], cameraID, None, None)
        for name in ('broadcast_updatedAlarmEvent', 'broadcast_updatedAreas'):
            p = mock.patch.object(SocketIO_events, name, create=True)
            p.start()
            self.addCleanup(p.stop)

    def test_camera_alarm_is_logged_with_its_camera_and_notified_with_a_snapshot(self):
        from modules import Notification
        cid = self.camera_in(3)
        self.alert(DB['cameras'][cid]['SensorID'], 3)
        self.assertEqual(DB['events'][0]['CameraID'], cid)
        args, kwargs = Notification.alarm.call_args
        self.assertEqual(args, (DB['events'][0]['AlarmEventID'], 'Zóna 3', 'Garáž – pohyb', 'Garáž'))
        self.assertTrue(kwargs['image'].startswith('/api/snapshots/'))
        self.assertEqual(len(DB['snapshots']), 3)

    def test_sensor_alarm_without_camera_is_notified_at_once(self):
        from modules import Notification
        DB['sensors'][900] = {'SensorID': 900, 'Name': 'Dveře', 'Type': 'magnet', 'DigitalPin': 17}
        self.alert(900, 3)
        Notification.alarm.assert_called_once_with(DB['events'][0]['AlarmEventID'], 'Zóna 3', 'Dveře', None, image=None)
        self.assertIsNone(DB['events'][0]['CameraID'])


if __name__ == '__main__':
    import unittest
    unittest.main()
