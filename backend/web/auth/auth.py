from flask import Blueprint, render_template, jsonify, request
from modules import query, AlarmFunctions, GarageGate, cameras
from werkzeug.security import generate_password_hash, check_password_hash
from web import SocketIO_events
import time
from flask_jwt_extended import create_access_token
from flask_jwt_extended import create_refresh_token
from flask_jwt_extended import set_refresh_cookies
from flask_jwt_extended import get_jwt
from flask_jwt_extended import get_jwt_identity
from flask_jwt_extended import jwt_required
from flask_jwt_extended import JWTManager
from flask_jwt_extended import set_access_cookies
from flask_jwt_extended import unset_jwt_cookies
from flask_jwt_extended import get_csrf_token
from datetime import datetime
from datetime import timedelta
from datetime import timezone

auth = Blueprint('auth', __name__)


def authenticate(user, passw):
    result = bool
    userdata = query.get_User(user)
    if len(userdata) == 0:  # if is not in database, length of list is 0
        result = False
    else:  # user found in databe -> check the password
        hashpass = userdata[0]['Pass']
        result = check_password_hash(hashpass, passw)
    return result


def _token_version(user):
    return int(user.get('TokenVersion') or 0)


def _jwt_user():
    """The current JWT's user, or None if deleted or its TokenVersion changed."""
    rows = query.get_User(get_jwt_identity())
    if len(rows) == 0 or _token_version(rows[0]) != get_jwt().get('tv'):
        return None
    return rows[0]


def _issue_tokens(response, user):
    """Set a fresh access and refresh cookie; returns the access token.

    The refresh token carries the user's TokenVersion: raising it in the DB
    (password change, "log out everywhere") invalidates every refresh token.
    """
    claims = {'tv': _token_version(user)}
    access_token = create_access_token(
        identity=user['UserName'], additional_claims=claims)
    refresh_token = create_refresh_token(
        identity=user['UserName'], additional_claims=claims)
    set_access_cookies(response, access_token)
    set_refresh_cookies(response, refresh_token)
    return access_token


@auth.route('/api/auth/refresh', methods=['POST'])
@jwt_required(refresh=True)
def refresh():
    user = _jwt_user()
    if user is None:
        response = jsonify({"msg": "refresh token revoked"})
        unset_jwt_cookies(response)
        return response, 401
    response = jsonify({'username': user['UserName'], 'role': user['AccountType']})
    _issue_tokens(response, user)
    return response


@auth.route('/api/auth/logoutAll', methods=['POST'])
@jwt_required()
def logout_all():
    """Log the current user out on every device."""
    rows = query.get_User(get_jwt_identity())
    if len(rows) > 0:
        query.bump_TokenVersion(rows[0]['UserID'])
    # nginx checks the login only when a stream opens: restarting go2rtc
    # closes the streams already running on this user's other devices
    cameras.restart_streams()
    response = jsonify({"msg": "logged out everywhere"})
    unset_jwt_cookies(response)
    return response


@auth.route('/api/auth/login', methods=['GET', 'POST'])
def login():
    data = request.json
    password = data['password']
    username = data['username']
    auth_result = authenticate(username, password)
    if auth_result == False:
        response = jsonify({"msg": "login not successful"})
        return response, 401
    user = query.get_User(username)[0]
    response = jsonify({'username': username, 'role': user['AccountType']})
    # sets csrf_access_token too, on JWT_COOKIE_DOMAIN, with an expiry
    _issue_tokens(response, user)

    print('user logged in!')
    return response, 201


@auth.route("/api/auth/logout", methods=['GET', 'POST'])
def logout():
    response = jsonify({"msg": "logout successful"})
    unset_jwt_cookies(response)
    return response


@auth.route("/api/auth/gettest", methods=['GET'])
def gettest():
    response = jsonify({"msg": "jwt ok"})
    return response


@auth.route("/api/auth/checktoken", methods=['GET'])
@jwt_required()
def checktoken():
    """Valid access token of a user whose TokenVersion still matches.

    nginx also calls this as auth_request before opening the camera stream
    (/api/ws), so "log out everywhere" cuts off video too.
    """
    if _jwt_user() is None:
        return jsonify({"msg": "token revoked"}), 401
    return jsonify({"msg": "jwt ok"})
