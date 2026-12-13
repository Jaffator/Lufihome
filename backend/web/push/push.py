"""Web Push devices of the logged-in user (issue #18): "Povolit notifikace na
tomto zařízení", the list of my devices, "Odebrat" and a test notification.

A device is the browser's PushSubscription (endpoint + keys). The same
endpoint subscribing again only updates it, and moves to whoever is logged in
now (a shared tablet changes hands).
"""
import os

from flask import Blueprint, jsonify, request
from flask_jwt_extended import get_jwt_identity, jwt_required

from modules import Notification, query
from web.system.system import refresh_expiring_jwts

push = Blueprint('push', __name__)
push.after_request(refresh_expiring_jwts)

MAX_ENDPOINT = 500
MAX_KEY = 255
MAX_NAME = 100


def _me():
    rows = query.get_User(get_jwt_identity())
    return rows[0] if rows else None


def _bad(msg):
    return jsonify({'msg': msg}), 400


def _text(value, limit):
    return isinstance(value, str) and 0 < len(value) <= limit


@push.route('/api/push/key', methods=['GET'])
@jwt_required()
def key():
    public = os.environ.get('VAPID_PUBLIC_KEY')
    if not public:
        return jsonify({'msg': 'Notifikace nejsou na serveru nastavené (VAPID).'}), 503
    return jsonify({'publicKey': public})


@push.route('/api/push/subscribe', methods=['POST'])
@jwt_required()
def subscribe():
    data = request.json or {}
    sub = data.get('subscription') or {}
    keys = sub.get('keys') or {} if isinstance(sub, dict) else {}
    endpoint = sub.get('endpoint') if isinstance(sub, dict) else None
    if not (_text(endpoint, MAX_ENDPOINT) and endpoint.startswith('https://')):
        return _bad('Neplatné zařízení (endpoint).')
    if not (isinstance(keys, dict) and _text(keys.get('p256dh'), MAX_KEY) and _text(keys.get('auth'), MAX_KEY)):
        return _bad('Neplatné zařízení (klíče).')
    name = data.get('deviceName')
    name = name.strip()[:MAX_NAME] if isinstance(name, str) and name.strip() else 'Zařízení'
    me = _me()
    if me is None:
        return jsonify({'msg': 'Neznámý uživatel'}), 401
    query.upsert_PushSubscription(me['UserID'], endpoint, keys['p256dh'], keys['auth'], name)
    return jsonify({'msg': 'Notifikace na tomto zařízení povoleny'})


@push.route('/api/push/devices', methods=['GET'])
@jwt_required()
def devices():
    me = _me()
    if me is None:
        return jsonify([])
    return jsonify([{'Id': d['Id'], 'DeviceName': d['DeviceName'], 'Endpoint': d['Endpoint'],
                     'CreatedAt': _iso(d.get('CreatedAt')), 'LastSuccessAt': _iso(d.get('LastSuccessAt'))}
                    for d in query.get_PushSubscriptions_by_user(me['UserID'])])


def _iso(when):
    return when.isoformat(timespec='seconds') if when else None


@push.route('/api/push/remove', methods=['POST'])
@jwt_required()
def remove():
    me = _me()
    subID = (request.json or {}).get('Id')
    if me is None or not isinstance(subID, int) or isinstance(subID, bool):
        return _bad('Neplatné zařízení.')
    query.delete_PushSubscription(subID, me['UserID'])  # only one of mine
    return jsonify({'msg': 'Zařízení odebráno'})


@push.route('/api/push/test', methods=['POST'])
@jwt_required()
def test():
    Notification.send_test(get_jwt_identity())
    return jsonify({'msg': 'Testovací notifikace odeslána'})
