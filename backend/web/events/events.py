"""The one event log, an alarm's detail and its snapshots (issue #19).

GET /api/events?from=YYYY-MM-DD&to=YYYY-MM-DD&filter=alarms|all
GET /api/events/alarm/<id>
GET /api/snapshots/<uuid>[?exp=&sig=]

A snapshot is served to a logged-in user, or to anyone with a link signed for
it (the notification's picture). Behind nginx (SNAPSHOT_ACCEL_PREFIX set) the
file goes out through X-Accel-Redirect to an internal location; SNAPSHOT_DIR
itself is never served.
"""
import os
import re
from datetime import datetime, timedelta

from flask import Blueprint, Response, jsonify, request, send_file
from flask_jwt_extended import jwt_required, verify_jwt_in_request

from modules import query, snapshots
from web.system.system import refresh_expiring_jwts

events = Blueprint('events', __name__)
events.after_request(refresh_expiring_jwts)

FILTERS = {'alarms': True, 'all': False}
UUID = re.compile(r'^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$')
CACHE = 'private, max-age=86400'  # a snapshot never changes


def _day(text):
    return datetime.strptime(text or '', '%Y-%m-%d')


def _bad(msg):
    return jsonify({'msg': msg}), 400


def _iso(value):
    return value.isoformat(sep=' ') if isinstance(value, datetime) else value


def _json(row):
    return {k: _iso(v) for k, v in row.items()}


@events.route('/api/events', methods=['GET'])
@jwt_required()
def log():
    try:
        start = _day(request.args.get('from'))
        end = _day(request.args.get('to')) + timedelta(days=1) - timedelta(seconds=1)
    except ValueError:
        return _bad('Neplatné datum.')
    alarmsOnly = FILTERS.get(request.args.get('filter', 'alarms'))
    if alarmsOnly is None:
        return _bad('Neplatný filtr.')
    return jsonify([_json(row) for row in query.get_EventLog(start, end, alarmsOnly)])


@events.route('/api/events/alarm/<int:eventID>', methods=['GET'])
@jwt_required()
def alarm(eventID):
    """The alarm with its snapshots by camera; a failed snapshot has Id null."""
    event = query.get_Event(eventID)
    if not event or event.get('Type', 'alarm') != 'alarm':
        return jsonify({'msg': 'Poplach nenalezen.'}), 404
    byCamera = {}
    for snap in query.get_AlarmSnapshots(eventID):
        camera = byCamera.setdefault(snap['CameraId'], {
            'CameraID': snap['CameraId'], 'Name': snap.get('CameraName') or 'smazaná kamera', 'snapshots': []})
        camera['snapshots'].append({'Seq': snap['Seq'], 'Id': snap['Id'] if snap['Path'] else None,
                                    'TakenAt': _iso(snap['TakenAt'])})
    cameras = sorted(byCamera.values(), key=lambda c: c['CameraID'])
    for camera in cameras:
        camera['snapshots'].sort(key=lambda s: s['Seq'])
    return jsonify({'event': _json(event), 'cameras': cameras})


@events.route('/api/snapshots/<snapshotID>', methods=['GET'])
def snapshot(snapshotID):
    if not UUID.match(snapshotID):
        return jsonify({'msg': 'Snímek nenalezen.'}), 404
    exp, sig = request.args.get('exp'), request.args.get('sig')
    # a valid signed link wins, whatever cookie the request carries
    if not (sig and snapshots.verify(snapshotID, exp, sig)):
        try:
            verify_jwt_in_request()
        except Exception:
            return jsonify({'msg': 'Nepřihlášen.'}), 401
    path = snapshots.file_path(query.get_AlarmSnapshot(snapshotID))
    if not path:
        return jsonify({'msg': 'Snímek nenalezen.'}), 404
    prefix = os.environ.get('SNAPSHOT_ACCEL_PREFIX')
    if prefix:
        rel = os.path.relpath(path, os.path.realpath(snapshots.snapshot_dir())).replace(os.sep, '/')
        response = Response(status=200, mimetype='image/jpeg')
        response.headers['X-Accel-Redirect'] = prefix.rstrip('/') + '/' + rel
    else:
        if not os.path.isfile(path):
            return jsonify({'msg': 'Snímek nenalezen.'}), 404
        response = send_file(path, mimetype='image/jpeg')
    response.headers['Cache-Control'] = CACHE
    return response
