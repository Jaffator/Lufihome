"""Camera API (issues #15, #16): Setting card "Kamery", the Dashboard carousel
and the manual switch hlídá / nehlídá.

Every logged-in user may watch every camera and use the switch, so these need
only a login.
"""
from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from modules import AlarmFunctions, camera_alarm, cameras, go2rtc
from web import SocketIO_events
from web.system.system import refresh_expiring_jwts

camera = Blueprint('camera', __name__)
camera.after_request(refresh_expiring_jwts)


def _changed(msg, **extra):
    """After a change in Setting: update go2rtc now and tell every client."""
    body = dict(msg=msg, **extra)
    try:
        cameras.sync_streams()
    except go2rtc.Go2rtcError as err:
        print(f'Camera streams not synced: {err}')
        # the stream loop keeps trying; the camera is saved anyway
        body['warning'] = 'Uloženo, ale go2rtc teď neodpovídá; obraz se objeví, až naběhne.'
    AlarmFunctions.reinit_alarm()  # refresh the sensor list (virtual motion sensor)
    camera_alarm.request_sync()  # new camera: set its alarm to its zones
    SocketIO_events.broadcast_cameras()
    return jsonify(body), 200


def _bad(err):
    return jsonify({'msg': str(err)}), 400


@camera.route('/api/cameras', methods=['GET'])
@jwt_required()
def dashboard():
    return jsonify(camera_alarm.with_guard_state(cameras.dashboard_list()))


@camera.route('/api/cameras/setting', methods=['GET'])
@jwt_required()
def setting():
    return jsonify({'cameras': cameras.setting_list(), 'tapoPasswordSet': cameras.tapo_password_set()})


@camera.route('/api/cameras/new', methods=['POST'])
@jwt_required()
def new():
    try:
        cameraID = cameras.add_camera(request.json or {})
    except cameras.CameraError as err:
        return _bad(err)
    return _changed('Kamera přidána', CameraID=cameraID)


@camera.route('/api/cameras/update', methods=['POST'])
@jwt_required()
def update():
    try:
        cameras.update_camera(request.json or {})
    except cameras.CameraError as err:
        return _bad(err)
    return _changed('Kamera uložena')


@camera.route('/api/cameras/delete', methods=['POST'])
@jwt_required()
def delete():
    try:
        cameras.delete_camera((request.json or {}).get('CameraID'))
    except cameras.CameraError as err:
        return _bad(err)
    return _changed('Kamera smazána')


@camera.route('/api/cameras/test', methods=['POST'])
@jwt_required()
def test():
    try:
        return jsonify(cameras.test_connection(request.json or {}))
    except cameras.CameraError as err:
        return _bad(err)


@camera.route('/api/cameras/tapoAccount', methods=['POST'])
@jwt_required()
def tapo_account():
    try:
        cameras.set_tapo_password((request.json or {}).get('Password'))
    except cameras.CameraError as err:
        return _bad(err)
    camera_alarm.reset()  # log in again and resend the alarm state
    camera_alarm.request_sync()
    return jsonify({'msg': 'Heslo k účtu Tapo uloženo'}), 200


@camera.route('/api/cameras/guard', methods=['POST'])
@jwt_required()
def guard():
    """Manual switch: {CameraID, Guard: true/false}; lasts until the zone changes."""
    data = request.json or {}
    try:
        camera_alarm.set_manual(data.get('CameraID'), data.get('Guard'), get_jwt_identity())
    except cameras.CameraError as err:
        return _bad(err)
    return jsonify({'msg': 'Kamera hlídá' if data.get('Guard') else 'Kamera nehlídá'}), 200
