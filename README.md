# LufiHome

[![Open Source](https://img.shields.io/badge/Open%20Source-%E2%9D%A4-brightgreen)](https://opensource.org/osd)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![OSI approved](https://img.shields.io/badge/OSI-approved%20license-3DA639?logo=opensourceinitiative&logoColor=white)](https://opensource.org/license/mit)
![Python](https://img.shields.io/badge/Python-3.9+-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-000000?logo=flask&logoColor=white)
![Vue 3](https://img.shields.io/badge/Vue-3-4FC08D?logo=vuedotjs&logoColor=white)
![Raspberry Pi](https://img.shields.io/badge/Raspberry%20Pi-A22846?logo=raspberrypi&logoColor=white)

A self-hosted home security and smart-home system running on a Raspberry Pi. It replaces a classic alarm panel with a mobile-friendly web app: arm and disarm the house by zones, watch every door and motion sensor live, open the garage gate and check room temperatures from anywhere.

Live instance: [lufihome.cz](https://lufihome.cz) (private, login required)

<p align="center">
  <img src="docs/screenshots/dashboard-disarmed.jpg" width="200" alt="Dashboard, all zones selected">
  <img src="docs/screenshots/arming-countdown.jpg" width="200" alt="Arming countdown">
  <img src="docs/screenshots/dashboard-armed.jpg" width="200" alt="Alarm armed, all zones secured">
  <img src="docs/screenshots/sensors.jpg" width="200" alt="Live sensor states">
</p>
<p align="center"><sub>Dashboard &rarr; arming countdown &rarr; house secured &rarr; live sensor states</sub></p>

## Features

- **Zone-based alarm**: arm the whole house, a night mode or individual zones (cellar, living room, workshop, garage, doors, guest room). Exit delay with countdown and beeper, siren on intrusion, numeric code to disarm.
- **Wireless remote**: physical ON/OFF remote buttons wired as inputs arm and disarm the whole house without the app.
- **Live sensors**: magnetic door/window contacts and PIR motion sensors on the Pi's GPIO; every state change is pushed to all open browsers over WebSockets.
- **Garage gate**: open/close from the phone, two magnetic sensors report *Open / Opening / Closing / Closed*.
- **Cameras**: Tapo cameras added in Setting (each with a motion sensor that joins zones), live view with sound in a Dashboard carousel with online/offline state, at home and from outside, through go2rtc behind the same login. Logging out everywhere closes running streams. A camera guards with its zones (after the exit delay): LufiHome turns its motion/person detection and its own siren alarm on, and off again (silencing the siren) when the zone is disarmed; a manual guard switch under the picture lasts until the zone is next secured or unsecured and is logged.
- **Temperatures**: Tuya Wi-Fi thermometers (Tuya Cloud API) and wired DHT22 sensors, stored on change and shown as daily charts (TempLog).
- **Event log**: one log of everything that is also notified: alarms (zone, sensor or camera), camera offline / online, failed arming, camera switched by hand, armed / disarmed with who did it. Filter *Poplachy / Vše* and by date, unread badge for alarms and alerts per user.
- **Alarm snapshots**: an alarm in a zone with cameras takes 3 snapshots (at 0, +3 and +8 s) from each online camera of the zone; the log shows the first with the count, the alarm's detail a gallery by camera (full screen on tap). Only for logged-in users; the alarm notification carries the first snapshot through a link signed for 2 hours (Android shows it). Kept 90 days by default (Setting &rarr; Others, 0 = forever); with under 1 GB free the oldest go first and the admins are told.
- **Push notifications**: Web Push to every device a user allowed it on (Android in the browser, iPhone 16.4+ as the app added to the home screen). Alerts (alarm, camera offline / online, failed arming) and, if wanted, info (armed / disarmed, camera switched by hand); tapping an alarm opens it.
- **User management**: multiple accounts, JWT cookie auth with CSRF protection, per-user notification switches (alerts on by default, info off) and devices.

## Architecture

```mermaid
flowchart LR
    subgraph Client["Phone / browser"]
        SPA["Vue 3 + Vuetify SPA<br/>Vuex store, Vue Router"]
    end

    subgraph Pi["Raspberry Pi"]
        NGINX["Reverse proxy (e.g. nginx)<br/>HTTPS, static files"]
        subgraph Backend["Gunicorn + gevent (one process)"]
            API["Flask REST API<br/>auth / alarm / system blueprints"]
            WS["Flask-SocketIO<br/>broadcast events"]
            T1["Alarm event thread<br/>GPIO interrupts"]
            T2["Arming beep thread"]
            T3["Siren thread"]
        end
        TEMP["Temperature reader<br/>(separate process, every 10 s)"]
        DB[("MariaDB<br/>homedb")]
        GPIO["GPIO<br/>magnet + PIR sensors,<br/>remote buttons, siren,<br/>gate relay, DHT22"]
    end

    TUYA["Tuya Cloud API"]
    PUSH["Web Push services<br/>(FCM, Apple, Mozilla)"]

    SPA -- "HTTPS /api (axios, JWT cookie)" --> NGINX
    SPA <-- "WebSocket /socket.io" --> NGINX
    NGINX --> API
    NGINX --> WS
    API --> DB
    API -- "queue: reinit_alarm" --> T1
    T1 <--> GPIO
    T2 --> GPIO
    T3 --> GPIO
    T1 --> DB
    T1 -- "sensor state, alerts" --> WS
    T1 --> PUSH
    TEMP --> TUYA
    TEMP --> GPIO
    TEMP --> DB
```

### Backend (`backend/`)

The backend is a single Gunicorn process with a gevent WebSocket worker. `Main.py` monkey-patches the standard library for gevent, creates the Flask app and starts three daemon threads that share state through the `AlarmFunctions` module:

| Component | File | Responsibility |
|---|---|---|
| App factory | `web/__init__.py` | Flask, CORS, JWT (cookies + CSRF), Socket.IO, registers blueprints |
| Auth API | `web/auth/auth.py` | `/api/auth/login`, `logout`, `checktoken` |
| Alarm API | `web/alarm/alarm.py` | areas, area definitions (sensor &rarr; zone), sensors, outputs, night mode, alarm code, arm / disarm / siren off |
| System API | `web/system/system.py` | users (with notification switches and device count), settings, gate switch, alarm log, unread messages |
| Push API | `web/push/push.py` | this user's notification devices: VAPID public key, subscribe, list, remove, test notification |
| Events API | `web/events/events.py` | `/api/events` (the one log, by days, `filter=alarms\|all`), `/api/events/alarm/<id>` (an alarm with its snapshots by camera), `/api/snapshots/<uuid>` (a JPEG for a logged-in user or a signed link, through nginx `X-Accel-Redirect`) |
| Socket.IO | `web/SocketIO_events.py` | `broadcast_sensorState`, `broadcast_updatedAreas`, `broadcast_gateState`, `broadcast_houseall`, `broadcast_nightmode`, `updateAlarmEvents`, ... |
| Alarm event loop | `modules/LoopAlarmEvent.py` | registers a GPIO edge interrupt for every sensor from the DB, evaluates events, re-initialises on `reinit_alarm` |
| Arming beeper | `modules/LoopAlarmArmBeep.py` | short beeps during the exit delay |
| Siren | `modules/LoopAlarmSireneSound.py` | drives the siren while an alert is active |
| Alarm helpers | `modules/AlarmFunctions.py` | shared state (`arming`, `alert`, sensor cache, queue), secure / unsecure house, confirm beeps |
| Garage gate | `modules/GarageGate.py` | pulses the gate relay, derives gate state from two contacts |
| Notifications | `modules/Notification.py`, `frontend/src/service-worker.js` | Web Push (pywebpush, VAPID) in a background thread to every device of users with `NotifyAlert` / `NotifyInfo` on; short Czech texts; alarm with `Urgency: high`, TTL 1 h; gone devices (404/410) deleted, 429/5xx retried once. The service worker (PWA, InjectManifest) shows them and opens the app on tap |
| Cameras | `modules/cameras.py`, `modules/go2rtc.py`, `modules/rtsp_probe.py`, `web/camera/camera.py` | cameras in Setting, registers their streams in go2rtc (at start, on change, every 30 s), connection test, online check |
| Camera alarm | `modules/camera_alarm.py` | turns each camera's detection and own alarm on/off with its zones or the manual switch, through the Tapo bridge (`deploy/tapo-bridge`, recent pytapo in Docker) in one native thread; retries every 60 s, never raises |
| Camera motion | `modules/camera_motion.py`, `modules/onvif_events.py` | one thread per camera holds an ONVIF pull-point subscription (port 2020, camera account, small own SOAP client: the Pi's Python 3.9 has no current ONVIF library) and subscribes again after an outage; motion in a secured zone alerts through the camera's motion sensor like any other sensor (`LoopAlarmEvent.alert`), unless the camera is switched off by hand; RTSP port silent for 2 min = "offline" warning, not an alarm (always in the event log, a notification only while the camera guards), and "online" when it is back |
| Event log | `modules/event_log.py` | writes every event to `AlarmEventLog` with its `Type`, marks alerts unread; arming / disarming with who did it |
| Snapshots | `modules/snapshots.py` | the alarm's snapshot series from go2rtc (`frame.jpeg`) in a native thread, notification with the first, HMAC-signed links, daily retention cleanup |
| Native threads | `modules/native_thread.py` | real OS threads under gevent: work started from RPi.GPIO's C thread (alarms) must not be a greenlet |
| Temperatures | `modules/LoopReadTemperature.py`, `classes/temperature.py` | polymorphic `TuyaSensor` / `DHT22Sensor`, writes to TempLog when the value changes by more than 0.2 °C |
| Data access | `modules/database.py`, `modules/query.py` | MariaDB connection and all SQL queries |

### Alarm flow

```mermaid
sequenceDiagram
    actor User
    participant App as Vue app
    participant API as Flask API
    participant Loop as Alarm thread
    participant HW as GPIO (sensors, siren)
    participant Push as Web Push

    User->>App: select zones, tap ARM
    App->>API: /api/startBeeping
    API->>HW: exit-delay beeps
    App->>API: /api/updateAreas (status = secured)
    API-->>App: Socket.IO broadcast_updatedAreas (all clients)

    HW->>Loop: edge interrupt (door opened / motion)
    Loop-->>App: broadcast_sensorState
    Loop->>Loop: sensor belongs to a secured zone?
    Loop->>HW: siren on
    Loop->>API: AlarmEventLog + UnreadMsg
    Loop->>Push: "🚨 Poplach – Garáž / Dveře · 14:32"
    Loop-->>App: updateAlarmEvents, zone = alert

    User->>App: enter code
    App->>API: /api/checkAlarmCode, /api/disarm
    API->>HW: siren off
```

The physical remote follows the same path: its buttons are inputs of type `remote alarm ON` / `remote alarm OFF`, and the event loop arms or disarms the whole house.

### Frontend (`frontend/`)

Vue 3 single-page app built with Vuetify 3 (Material Design, dark theme, mobile first).

- **Views**: Dashboard (alarm, cameras, gate, sensors), TempLog, Events (alarm log), Setting (users, sensors, cameras, zones, outputs, night mode, notifications), Edit account, Login.
- **State**: Vuex modules `auth`, `alarm`, `sensors`, `events`.
- **Realtime**: `plugins/socketToStore.js` maps every Socket.IO broadcast to a store commit, so all open devices stay in sync without polling.
- **API**: axios with credentials; the CSRF token from the cookie is sent in the `X-CSRF-TOKEN` header.

### Data model (MariaDB)

| Table | Content |
|---|---|
| `Sensors` | name, type (`magnet`, `pir`, `remote alarm ON/OFF`, `Tuya`, `DHT22`, `Tapo` = camera motion without pin), GPIO pin or Tuya device id |
| `Cameras` | name, address, encrypted camera account, go2rtc stream, its motion sensor, manual guard switch (`ManualOverride`: NULL = zone decides, 1/0) |
| `CameraLog` | old manual guard switch log, moved into `AlarmEventLog` and no longer written |
| `Areas` | zones and their status (`unsecured`, `secured`, `alert`) |
| `AreaDefiniton` | which sensors belong to which zone |
| `Nightmode` | zones armed in night mode |
| `Outputs` | outputs such as siren and gate relay |
| `AlarmEventLog` | the one event log: `Type` (`alarm`, `camera_offline`, `camera_online`, `arm_failed`, `camera_guard`, `armed`, `disarmed`), zone, sensor or camera name, `CameraID`, `UserName` (who), `Detail`, time |
| `AlarmSnapshots` | an alarm's snapshots: UUID, alarm, camera, 1-3, file under `SNAPSHOT_DIR` (NULL = could not be taken), time |
| `UnreadMsg` | unread alarms and alerts per user |
| `PushSubscriptions` | Web Push devices: user, endpoint and keys, device name, last successful delivery |
| `TempLog` | temperature history |
| `Users` | accounts, roles, notification switches `NotifyAlert` / `NotifyInfo` |
| `Setting` | alarm code, delays, encrypted Tuya API credentials and Tapo account password, gate sensors, `SnapshotRetentionDays` |

## Tech stack

| Layer | Technology |
|---|---|
| Hardware | Raspberry Pi, magnetic contacts, PIR sensors, wireless remote, siren and gate relay on GPIO, DHT22, Tuya Wi-Fi thermometers |
| Backend | Python, Flask, Flask-SocketIO (gevent), Flask-JWT-Extended, Flask-RESTful, Gunicorn, RPi.GPIO |
| Database | MariaDB |
| Integrations | Tuya Cloud API, Web Push (pywebpush) |
| Frontend | Vue 3, Vuetify 3, Vuex, Vue Router, Socket.IO client, Axios |

## Project structure

```
backend/
  Main.py              entry point, starts the background threads
  gunicorn_config.py
  web/                 Flask app: auth, alarm, system, camera, push and events blueprints, Socket.IO events
  modules/             alarm loops, garage gate, temperatures, notifications (Web Push), event log, snapshots, DB queries
  classes/             temperature sensor classes (Tuya, DHT22)
  _documents/          Raspberry Pi pinout, run command, DB migrations, VAPID key generator
frontend/
  src/views/           pages
  src/components/      cards and settings dialogs
  src/store/           Vuex modules
  src/plugins/         Vuetify, Socket.IO -> store bridge
deploy/
  go2rtc/              go2rtc config and systemd unit (camera streams)
  nginx/               /api/ws proxy to go2rtc with auth_request and Origin check, internal snapshot location
  wifi/                systemd unit that keeps Wi-Fi power saving off
docs/screenshots/
```

## Running it

Requirements: Raspberry Pi OS (GPIO features need a Pi), Python 3.9+, Node.js, MariaDB; for the camera alarm also Docker with Compose.

1. **Configuration**: copy `.env.example` to `.env`, fill in the database credentials and generate fresh secrets (commands are in the file). Export the variables in the shell or the systemd service that runs the backend. The backend refuses to start without them.
2. **Backend**
   ```bash
   cd backend
   python -m venv venv && source venv/bin/activate
   pip install -r requirements.txt
   gunicorn -k geventwebsocket.gunicorn.workers.GeventWebSocketWorker --config gunicorn_config.py 'Main:app'
   ```
   The API listens on `0.0.0.0:5000` (override with `GUNICORN_BIND`). Run `modules/LoopReadTemperature.py` as a separate service for temperature logging.
3. **Frontend**
   ```bash
   cd frontend
   npm install
   npm run serve     # development
   npm run build     # production build into frontend/dist
   ```
   The API and Socket.IO URLs are set in `src/axios.js`, `src/api.js` and `src/socket.js`.
4. Serve `frontend/dist` and proxy `/api` and `/socket.io` to the backend with nginx, behind HTTPS.
5. **Notifications**: run `backend/_documents/migrations/2026-12-10_web_push.sql` when deploying this version (it replaces `SendMsg` with `NotifyAlert` / `NotifyInfo` and drops the Pushbullet columns), generate a VAPID key pair with `python backend/_documents/gen_vapid_keys.py` and put it with `VAPID_SUBJECT` into `.env` (never into the repo; a new pair means every device has to allow notifications again). `pip uninstall pushbullet.py` removes the old library. Each user then opens Edit account &rarr; "Povolit notifikace na tomto zařízení" on every phone; on an iPhone first add LufiHome to the home screen. The Pi needs outgoing HTTPS to the push services (`*.push.apple.com`, `fcm.googleapis.com`). Push only works in the production build (`npm run build`), served over HTTPS.
6. **Cameras** (optional): run `backend/_documents/migrations/2026-12-09_cameras.sql`, install go2rtc as a service with `deploy/go2rtc/` (its config stays read-only and has no streams: Flask registers one per camera through go2rtc's localhost API), add `deploy/nginx/camera-maps.conf` to the `http` block and include `deploy/nginx/camera-ws.conf` in the HTTPS server. Only the WebSocket `/api/ws` is exposed, to logged-in users from `https://www.lufihome.cz` or `https://lufihome.cz`; go2rtc itself listens on `127.0.0.1` only. On a Pi on Wi-Fi also enable `deploy/wifi/wifi-powersave-off.service`. Each file starts with its install commands. Cameras are then added in Setting &rarr; Cameras (camera account from the Tapo app, zones, connection test); an existing setup with the garage camera in `go2rtc.env` must add it there again. For the camera alarm run `backend/_documents/migrations/2026-12-09_camera_alarm.sql`, start the Tapo bridge with `docker compose up -d --build` in `deploy/tapo-bridge/`, turn on Third-Party Compatibility in the Tapo app and enter the TP-Link account password in Setting &rarr; Cameras. The bridge runs recent pytapo, whose TPAP login newer camera firmware requires and which needs Python 3.11+ (more than the Pi's 3.9.2), listens on `127.0.0.1:8765` only (`TAPO_BRIDGE_URL` in LufiHome's env changes that) and gets the password from LufiHome with each call. If it is down, LufiHome keeps running and the cameras show "alarm kamery nenastaven"; `docker logs tapo-bridge-tapo-bridge-1` shows each call. An old in-process pytapo can be removed (`pip uninstall pytapo`). For camera motion as an alarm run `backend/_documents/migrations/2026-12-09_camera_motion.sql`; the camera sends motion only while it guards (its detection is on), over ONVIF on port 2020 with the camera account.
7. **Event log and snapshots**: run `backend/_documents/migrations/2026-12-10_snapshots_event_log.sql` (it adds `Type` and the other columns to `AlarmEventLog`, moves `CameraLog` into it and creates `AlarmSnapshots`), set `SNAPSHOT_DIR`, `SNAPSHOT_SECRET` and `SNAPSHOT_ACCEL_PREFIX` in `.env` (commands in `.env.example`), create the directory for the user running the backend and include `deploy/nginx/snapshots.conf` in the HTTPS server with its `alias` set to `SNAPSHOT_DIR`. nginx must never serve that directory any other way.

The database schema is not part of the repository yet; the tables above describe what the code expects.

## License

LufiHome is free and open-source software released under the [MIT License](LICENSE), an [OSI-approved](https://opensource.org/license/mit) open-source license. You may use, modify and distribute it, including commercially, as long as the copyright notice is kept. Contributions via issues and pull requests are welcome.
