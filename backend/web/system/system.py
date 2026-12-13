from flask import Blueprint, render_template, jsonify, request
from modules import query, AlarmFunctions, GarageGate, cameras
from classes import temperature
from werkzeug.security import generate_password_hash, check_password_hash
from web import SocketIO_events
import time
from flask_jwt_extended import jwt_required
from flask_jwt_extended import create_access_token
from flask_jwt_extended import get_jwt
from flask_jwt_extended import get_jwt_identity
from flask_jwt_extended import jwt_required
from flask_jwt_extended import set_access_cookies
from flask_jwt_extended import unset_jwt_cookies
from flask_jwt_extended import jwt_required
from datetime import datetime
from datetime import date
from datetime import timedelta
from datetime import timezone
system = Blueprint('system', __name__)

# check if header in request contain valid auth cookie¨


@system.after_request
def refresh_expiring_jwts(response):
    try:
        exp_timestamp = get_jwt()["exp"]
        # print(f'refresh token---system {exp_timestamp}')
        now = datetime.now(timezone.utc)
        target_timestamp = datetime.timestamp(now + timedelta(minutes=30))
        if target_timestamp > exp_timestamp:
            # keep the TokenVersion claim, or checktoken refuses the new token
            access_token = create_access_token(
                identity=get_jwt_identity(), additional_claims={'tv': get_jwt().get('tv')})
            set_access_cookies(response, access_token)
        return response
    except (RuntimeError, KeyError):
        # print('token expire---system')
        # Case where there is not a valid JWT. Just return the original response
        return response


@system.route('/api/pushSetting', methods=['POST'])
@jwt_required()
def pushSetting():
    arraySetting = []
    try:
        for setingName in request.json:
            if setingName not in SocketIO_events.BROADCASTABLE_SETTINGS:
                raise Exception(f'Setting "{setingName}" cannot be broadcast')
            setting = query.get_Setting(setingName)[0]
            if not setting:
                raise Exception(
                    f'Error DB read, check settingName: "{setingName}"')
            else:
                arraySetting.append(setting)
    except Exception as e:
        result = e
    else:
        result = True
        print('--- Read setting OK -> broadcast it to clients ---')
    finally:
        if result == True:
            SocketIO_events.broadcast_setting(arraySetting)
    return str(result)


@system.route('/api/gateSwitch', methods=['POST'])
@jwt_required()
def gateSwitch():
    try:
        GarageGate.apply_gate_switch()
        result = True
    except:
        result = "Problem when open gate"
    return jsonify(result)


@system.route('/api/getGateState', methods=['GET'])
@jwt_required()
def getGateState():
    # read both gate sensors now instead of trusting the stored state
    return jsonify(GarageGate.refresh_gate_state())


@system.route('/api/system/deleteUnreadAlarmMsg', methods=['POST'])
@jwt_required()
def deleteUnreadAlarmMsg():
    try:
        query.delete_unreadAlarmMsg(request.json["username"], "alarm")
    except Exception as err:
        response = jsonify({'msg': 'Error when get AlarmUnreadMsg'})
        return response, 400
    response = jsonify({'msg': 'Succesfull delete alarmEventsMsgs'})
    return response, 200


@system.route('/api/system/getUnreadAlarmMsg', methods=['POST'])
@jwt_required()
def getUnreadAlarmMsg():
    try:
        numberUnreadAlarmMsg = query.get_unreadMsg(
            request.json["username"], "alarm")
        msgdates = query.get_unreadMsg_dates(request.json["username"], "alarm")
        if not msgdates:
            oldestMsgDate = datetime.today()
            latestMsgDate = datetime.today()
            numberUnreadAlarmMsg = 0
        else:
            dateslist = []
            for date in msgdates:
                dateslist.append(date["TimeStamp"])
            oldestMsgDate = str(min(dateslist))
            latestMsgDate = str(max(dateslist))
        # print(oldestMsgDate)
        response = jsonify({'msgcount': numberUnreadAlarmMsg,
                           'latestDate': latestMsgDate, 'oldestDate': oldestMsgDate})
    except Exception as err:
        response = jsonify({'msg': 'Error when get AlarmUnreadMsg'})
        return response, 400
    return response, 200


@system.route('/api/getSetting', methods=['POST'])
@jwt_required()
def getSetting():
    arraySetting = []
    # if payload is array of JSONs
    try:
        for item in request.json:
            setting = query.get_Setting(item)
            arraySetting.append(setting[0])
        result = arraySetting
        # print(' --- ARRAY json setting')
    # if payload is single JSON
    except:
        result = query.get_Setting(request.json['settingName'])
        # print(' --- SINGLE json setting')
    return jsonify(result)


@system.route('/api/deleteUser', methods=['POST'])
@jwt_required()
def deleteUser():
    try:
        query.delete_User(request.json['UserID'])
        result = True
        cameras.restart_streams()  # close the deleted user's open streams
    except:
        result = f"Error delete user"
    return jsonify(result)


def _switch(data, name, default):
    """Notification switch NotifyAlert / NotifyInfo as 0/1 (default when missing)."""
    return int(bool(data.get(name, default)))


@system.route('/api/updateUser', methods=['POST'])
@jwt_required()
def updateUser():
    try:
        query.update_User(request.json['UserName'], request.json['email'],
                          _switch(request.json, 'NotifyAlert', True), _switch(request.json, 'NotifyInfo', False),
                          request.json['AccountType'], request.json['UserID'])
    except Exception as err:
        response = jsonify({'msg': 'Error when update User'})
        return response, 400
    response = jsonify({'msg': 'User was successfully updated'})
    return response, 200


@system.route('/api/updateUserPass', methods=['POST'])
@jwt_required()
def updateUserPass():
    passw = generate_password_hash(request.json['NewPass'])
    try:
        query.update_User_Pass(passw, request.json['UserID'])
    except Exception as err:
        response = jsonify({'msg': 'Error when update password'})
        return response, 400
    response = jsonify({'msg': 'New pass created'})
    return response, 200


@system.route('/api/newUser', methods=['POST'])
@jwt_required()
def newUser():
    passw = generate_password_hash(request.json['Pass'])
    try:
        query.set_newUser(request.json['UserName'], request.json['Email'], passw,
                          _switch(request.json, 'NotifyAlert', True), _switch(request.json, 'NotifyInfo', False),
                          request.json['AccountType'])
    except Exception as err:
        response = jsonify({'msg': 'User was not created'})
        return response, 400
    response = jsonify({'msg': 'New user successfully created'})
    return response, 200


@system.route('/api/useraccount', methods=['POST'])
@jwt_required()
def useraccount():
    try:
        user = query.get_User(request.json['username'])
    except Exception as err:
        response = jsonify({'msg': 'Error when get user data'})
        response.status_code = 400
        return response
    response = jsonify(user)
    return response, 200


@system.route('/api/system/getLogs', methods=['POST'])
@jwt_required()
def getLogs():
    try:
        startdate = str(request.json["startdate"]) + " 00:00:00"
        enddate = request.json["enddate"] + " 23:59:59"
        alarmLogs = query.get_AlarmLog(startdate, enddate)
    except Exception as err:
        response = jsonify({'msg': 'Error when getting logs'})
        response.status_code = 400
        return response
    response = jsonify(alarmLogs)
    return response, 200


@ system.route('/api/saveGateSensors', methods=['POST'])
@ jwt_required()
def saveGateSensors():
    try:
        query.set_Setting('GateSensorUp', request.json['gateUp'])
        query.set_Setting('GateSensorDown', request.json['gateDown'])
        result = True
    except:
        result = 'Error when saving gate sensors to DB'
    return jsonify(result)


@ system.route('/api/getAllSetting', methods=['POST'])
@ jwt_required()
def getAllSetting():
    result = query.get_allSetting(True)
    return jsonify(result)


@ system.route('/reinit_alarm', methods=['POST'])
@ jwt_required()
def reinit():
    AlarmFunctions.reinit_alarm()
    return jsonify(True)


@ system.route('/api/getSensorsState', methods=['GET', 'POST'])
@ jwt_required()
def getSensorsState():
    result = AlarmFunctions.get_sensors_state()
    return jsonify(result)


@ system.route('/api/getUsers', methods=['GET', 'POST'])
@ jwt_required()
def getUsers():
    result = query.get_allUsers()
    devices = query.get_PushSubscription_counts()
    for item in result:
        item['Pass'] = ""
        item['Devices'] = devices.get(item['UserID'], 0)  # admin sees only how many
    return jsonify(result)

@ system.route('/api/getTempData', methods=['GET', 'POST'])
@ jwt_required()
def getTempData():
    try:
        tempdata = temperature.read_temps()
        return jsonify(tempdata)
    except Exception as err:
        response = jsonify({'msg': 'Error when getting temp data'})
        response.status_code = 400
        return response

@ system.route('/api/getTempSensors', methods=['GET', 'POST'])
@ jwt_required()
def getTempSensors():
    print('gettempsenosr')
    try:
        tempSensors = temperature.get_dataStructure_tempSensors()
        return jsonify(tempSensors)
    except Exception as err:
        response = jsonify({'msg': 'Error when getting list of temp sensors'})
        response.status_code = 400
        return response

@ system.route('/api/getTempGraph', methods=['GET', 'POST'])
@ jwt_required()
def getTempGraph():
    try:
        all_chart_data = {}
        tempsesnors = temperature.get_dataStructure_tempSensors()
        for sensor in tempsesnors:
            chart_data = []
            for data in query.get_temp_record(sensor['temp_id']):
                chart_data.append({
                    'x': data['DateTime'].strftime('%Y-%m-%d %H:%M:%S'),  # Formátování data jako text .strftime('%Y-%m-%d %H:%M:%S'),
                    'y': data['Temperature']  # Hodnota teploty
                })
            all_chart_data[sensor['temp_id']] = chart_data
        return jsonify(all_chart_data)
    except Exception as err:
        response = jsonify({'msg': 'Error when getting list of temp sensors'})
        response.status_code = 400
        return response



# @system.route('api/checkConnection', methods=['GET', 'POST'])
# def checkConnection():
#     result = True
#     return jsonify(result)


@ system.route('/api/setSetting', methods=['POST'])
@ jwt_required()
def setSetting():
    arraySetting = []
    # if payload is array of JSONs
    try:
        try:
            for item in request.json:
                query.set_Setting(item['settingName'], item['value'])

        # if payload is single JSON
        except:
            query.set_Setting(
                request.json['settingName'], request.json['value'])

    except:
        response = jsonify(True)
        response.status_code = 400
        return response
    response = jsonify(True)
    return response, 200
