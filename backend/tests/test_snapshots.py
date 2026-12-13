"""Snapshots of an alarm (issue #19): the series, signed links, retention.

Reuses the fakes of test_cameras_api (in-memory DB behind modules.query).
go2rtc, the camera probe, the clock and the delivery thread are stubbed.
Run from backend/: python -m unittest tests.test_snapshots
"""
import os
import shutil
import tempfile
import threading
import unittest
import uuid
from datetime import datetime, timedelta
from unittest import mock

from tests.test_cameras_api import DB, CamerasApiBase, _query, events

from modules import Notification, snapshots  # Notification is a mock

JPEG = b'\xff\xd8\xff\xe0fake-jpeg'
T0 = datetime(2026, 12, 10, 14, 32, 5)


def install_snapshot_queries():
    """AlarmSnapshots in the fake DB."""
    DB['snapshots'] = []

    def insert(id, eventID, cameraID, seq, path, takenAt):
        DB['snapshots'].append({'Id': id, 'AlarmEventLogId': eventID, 'CameraId': cameraID,
                                'Seq': seq, 'Path': path, 'TakenAt': takenAt})

    _query.insert_AlarmSnapshot = insert
    _query.get_AlarmSnapshot = lambda id: next((dict(s) for s in DB['snapshots'] if s['Id'] == id), None)
    _query.get_AlarmSnapshots = lambda eventID: [dict(s) for s in DB['snapshots'] if s['AlarmEventLogId'] == eventID]
    _query.get_AlarmSnapshots_before = lambda cutoff: [dict(s) for s in DB['snapshots'] if s['TakenAt'] < cutoff]
    _query.get_AlarmSnapshots_oldest = lambda limit: sorted(
        (dict(s) for s in DB['snapshots']), key=lambda s: s['TakenAt'])[:limit]

    def delete(ids):
        DB['snapshots'] = [s for s in DB['snapshots'] if s['Id'] not in set(ids)]

    _query.delete_AlarmSnapshots = delete


class SnapshotBase(CamerasApiBase):
    def setUp(self):
        super().setUp()
        install_snapshot_queries()
        self.dir = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.dir, True)
        env = mock.patch.dict(os.environ, {'SNAPSHOT_DIR': self.dir, 'SNAPSHOT_SECRET': 'snap-secret'})
        env.start()
        self.addCleanup(env.stop)
        snapshots.reset()
        self.now = T0
        self.slept = []
        self.fetched = []
        self.offline = set()
        self.broken = set()

        def sleep(seconds):
            self.slept.append(seconds)
            self.now += timedelta(seconds=seconds)

        def fetch(streamID):
            self.fetched.append(streamID)
            if streamID in self.broken:
                raise OSError('go2rtc: no frame')
            return JPEG

        for name, value in (('_spawn', lambda fn, *args: fn(*args)), ('_sleep', sleep),
                            ('_now', lambda: self.now), ('_fetch_frame', fetch),
                            ('_is_online', lambda camera: camera['CameraID'] not in self.offline)):
            p = mock.patch.object(snapshots, name, value)
            p.start()
            self.addCleanup(p.stop)
        Notification.reset_mock()

    def camera_in(self, areaID, name='Garáž'):
        return self.add(Name=name, AreaIDs=[areaID])

    def capture(self, eventID=41, areaID=3):
        sent = []
        snapshots.capture_alarm(eventID, areaID, sent.append)
        return sent


class SeriesTest(SnapshotBase):
    def test_three_snapshots_at_0_3_8_seconds_from_each_online_camera_of_the_zone(self):
        a = self.camera_in(3, 'Garáž')
        b = self.camera_in(3, 'Dvůr')
        self.camera_in(2, 'Jinde')  # another zone
        self.capture()
        rows = sorted(DB['snapshots'], key=lambda s: (s['CameraId'], s['Seq']))
        self.assertEqual([(s['CameraId'], s['Seq']) for s in rows],
                         [(a, 1), (a, 2), (a, 3), (b, 1), (b, 2), (b, 3)])
        self.assertEqual(sorted({s['TakenAt'] - T0 for s in rows}),
                         [timedelta(0), timedelta(seconds=3), timedelta(seconds=8)])
        for s in rows:
            self.assertEqual(s['Path'], '2026/12/41_%d_%d.jpg' % (s['CameraId'], s['Seq']))
            with open(os.path.join(self.dir, s['Path']), 'rb') as f:
                self.assertEqual(f.read(), JPEG)
            uuid.UUID(s['Id'])  # ids are UUIDs, not counters

    def test_the_notification_goes_with_the_first_snapshot(self):
        self.camera_in(3)
        sent = self.capture()
        self.assertEqual(len(sent), 1)
        first = next(s for s in DB['snapshots'] if s['Seq'] == 1)
        self.assertTrue(sent[0].startswith('/api/snapshots/%s?' % first['Id']), sent[0])

    def test_cameras_are_taken_at_the_same_time(self):
        import time
        for name in ('A', 'B', 'C'):
            self.camera_in(3, name)
        slow = self.fetched

        def fetch(streamID):
            time.sleep(0.3)
            slow.append(streamID)
            return JPEG

        with mock.patch.object(snapshots, '_fetch_frame', fetch):
            started = time.monotonic()
            snapshots.capture_alarm(41, 3, lambda link: None)
        self.assertLess(time.monotonic() - started, 3 * 3 * 0.3 - 0.5)  # not one after another
        self.assertEqual(len(DB['snapshots']), 9)

    def test_offline_camera_is_skipped(self):
        cid = self.camera_in(3)
        self.offline.add(cid)
        sent = self.capture()
        self.assertEqual(DB['snapshots'], [])
        self.assertEqual(sent, [None])  # the notification still goes, without a picture

    def test_zone_without_camera_notifies_at_once(self):
        sent = self.capture()
        self.assertEqual(sent, [None])
        self.assertEqual(self.slept, [])

    def test_a_failed_snapshot_is_recorded_without_a_file(self):
        cid = self.camera_in(3)
        self.broken.add(DB['cameras'][cid]['StreamID'])
        sent = self.capture()
        self.assertEqual(sent, [None])
        self.assertEqual([(s['Seq'], s['Path']) for s in DB['snapshots']], [(1, None), (2, None), (3, None)])

    def test_another_alarm_in_the_zone_during_a_series_starts_no_new_one(self):
        self.camera_in(3)
        started = []
        with mock.patch.object(snapshots, '_spawn', lambda fn, *args: started.append(args)):
            first = self.capture(41)
            second = self.capture(42)
        self.assertEqual(len(started), 1)
        self.assertEqual(first, [])  # sent by the series, with its first snapshot
        self.assertEqual(second, [None])  # at once, without a picture

    def test_after_the_series_the_next_alarm_starts_a_new_one(self):
        self.camera_in(3)
        self.capture(41)
        self.capture(42)
        self.assertEqual({s['AlarmEventLogId'] for s in DB['snapshots']}, {41, 42})

    def test_notify_once_even_when_the_series_crashes(self):
        self.camera_in(3)
        with mock.patch.object(snapshots, '_take', side_effect=RuntimeError('DB down')):
            sent = self.capture()
        self.assertEqual(sent, [None])
        self.capture(42)  # the zone is free again
        self.assertEqual(len(DB['snapshots']), 3)

    def test_real_spawn_runs_in_another_thread(self):
        done = threading.Event()
        snapshots.reset()
        with mock.patch.object(snapshots, '_spawn', snapshots.native_thread.start):
            snapshots._spawn(done.set)
        self.assertTrue(done.wait(5))


class SignedLinkTest(SnapshotBase):
    def test_valid_for_two_hours(self):
        sid = str(uuid.uuid4())
        url = snapshots.signed_url(sid, now=T0)
        params = dict(p.split('=') for p in url.split('?')[1].split('&'))
        self.assertTrue(snapshots.verify(sid, params['exp'], params['sig'], now=T0 + timedelta(minutes=119)))
        self.assertFalse(snapshots.verify(sid, params['exp'], params['sig'], now=T0 + timedelta(minutes=121)))

    def test_only_for_its_own_snapshot(self):
        sid, other = str(uuid.uuid4()), str(uuid.uuid4())
        params = dict(p.split('=') for p in snapshots.signed_url(sid, now=T0).split('?')[1].split('&'))
        self.assertFalse(snapshots.verify(other, params['exp'], params['sig'], now=T0))

    def test_a_longer_expiry_breaks_the_signature(self):
        sid = str(uuid.uuid4())
        params = dict(p.split('=') for p in snapshots.signed_url(sid, now=T0).split('?')[1].split('&'))
        later = str(int(params['exp']) + 86400)
        self.assertFalse(snapshots.verify(sid, later, params['sig'], now=T0))

    def test_expiry_must_be_written_as_signed(self):
        sid = str(uuid.uuid4())
        params = dict(p.split('=') for p in snapshots.signed_url(sid, now=T0).split('?')[1].split('&'))
        self.assertFalse(snapshots.verify(sid, '0' + params['exp'], params['sig'], now=T0))

    def test_garbage_is_refused(self):
        sid = str(uuid.uuid4())
        for exp, sig in ((None, None), ('abc', 'x'), ('', ''), ('1' * 30, 'x' * 300)):
            self.assertFalse(snapshots.verify(sid, exp, sig, now=T0))


class RetentionTest(SnapshotBase):
    def setUp(self):
        super().setUp()
        self.free = 10 * 2**30
        p = mock.patch.object(snapshots, '_free_bytes', lambda path: self.free)
        p.start()
        self.addCleanup(p.stop)

    def snap(self, days_old, eventID=1):
        sid = str(uuid.uuid4())
        taken = T0 - timedelta(days=days_old)
        rel = taken.strftime('%Y/%m/') + sid + '.jpg'
        os.makedirs(os.path.join(self.dir, os.path.dirname(rel)), exist_ok=True)
        with open(os.path.join(self.dir, rel), 'wb') as f:
            f.write(JPEG)
        _query.insert_AlarmSnapshot(sid, eventID, 1, 1, rel, taken)
        return sid, os.path.join(self.dir, rel)

    def test_older_than_90_days_is_deleted_with_its_file(self):
        old, old_file = self.snap(91)
        new, new_file = self.snap(89)
        snapshots.cleanup(now=T0)
        self.assertEqual([s['Id'] for s in DB['snapshots']], [new])
        self.assertFalse(os.path.exists(old_file))
        self.assertTrue(os.path.exists(new_file))

    def test_retention_from_setting(self):
        DB['settings']['SnapshotRetentionDays'] = '10'
        self.snap(11)
        keep, _ = self.snap(9)
        snapshots.cleanup(now=T0)
        self.assertEqual([s['Id'] for s in DB['snapshots']], [keep])

    def test_zero_keeps_everything(self):
        DB['settings']['SnapshotRetentionDays'] = '0'
        self.snap(1000)
        snapshots.cleanup(now=T0)
        self.assertEqual(len(DB['snapshots']), 1)

    def test_failed_snapshot_rows_go_too(self):
        _query.insert_AlarmSnapshot(str(uuid.uuid4()), 1, 1, 1, None, T0 - timedelta(days=100))
        snapshots.cleanup(now=T0)
        self.assertEqual(DB['snapshots'], [])

    def test_low_disk_deletes_the_oldest_first_and_tells_the_admins(self):
        oldest, _ = self.snap(30)
        newer, _ = self.snap(5)
        self.free = 500 * 2**20

        def delete(ids):
            DB['snapshots'] = [s for s in DB['snapshots'] if s['Id'] not in set(ids)]
            self.free += 600 * 2**20  # deleting frees space

        with mock.patch.object(_query, 'delete_AlarmSnapshots', delete), \
                mock.patch.object(snapshots, 'BATCH', 1):
            snapshots.cleanup(now=T0)
        self.assertEqual([s['Id'] for s in DB['snapshots']], [newer])
        Notification.disk_low.assert_called_once_with(1)

    def test_disk_full_of_something_else_does_not_wipe_every_snapshot(self):
        for days in (30, 20, 10):
            self.snap(days)
        self.free = 100 * 2**20  # deleting snapshots frees (almost) nothing
        with mock.patch.object(snapshots, 'BATCH', 1):
            snapshots.cleanup(now=T0)
        self.assertEqual(len(DB['snapshots']), 2)  # one batch, then it gives up
        Notification.disk_low.assert_called_once_with(1)
        self.assertEqual(events('disk_low'), [('disk_low', None, None, None, '1')])

    def test_enough_space_sends_nothing(self):
        self.snap(5)
        snapshots.cleanup(now=T0)
        Notification.disk_low.assert_not_called()

    def test_a_missing_file_does_not_stop_the_cleanup(self):
        sid, path = self.snap(100)
        os.remove(path)
        snapshots.cleanup(now=T0)
        self.assertEqual(DB['snapshots'], [])

    def test_paths_outside_the_snapshot_dir_are_never_deleted(self):
        outside = os.path.join(tempfile.mkdtemp(), 'keep.jpg')
        self.addCleanup(shutil.rmtree, os.path.dirname(outside), True)
        open(outside, 'wb').close()
        _query.insert_AlarmSnapshot(str(uuid.uuid4()), 1, 1, 1, '../' + os.path.basename(os.path.dirname(outside)) + '/keep.jpg',
                                    T0 - timedelta(days=100))
        snapshots.cleanup(now=T0)
        self.assertTrue(os.path.exists(outside))


if __name__ == '__main__':
    unittest.main()
