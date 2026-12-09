"""Camera API (issue #15): Setting card "Kamery" and the Dashboard carousel.

Every logged-in user may watch every camera, so the list needs only a login.
"""
from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required

from modules import AlarmFunctions, cameras, go2rtc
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
    SocketIO_events.broadcast_cameras()
    return jsonify(body), 200


def _bad(err):
    return jsonify({'msg': str(err)}), 400


@camera.route('/api/cameras', methods=['GET'])
@jwt_required()
def dashboard():
    return jsonify(cameras.dashboard_list())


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
    return jsonify({'msg': 'Heslo k účtu Tapo uloženo'}), 200
