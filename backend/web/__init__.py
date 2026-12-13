from flask import Flask
from flask_socketio import SocketIO
from flask_cors import CORS
from flask_jwt_extended import JWTManager
from datetime import timedelta
import os
# None, async_mode='eventlet', cors_allowed_origins="*", message_queue='redis://'

# cors_allowed_origins is set in create_app, from CORS_ORIGINS
socketio = SocketIO(None, async_mode='gevent', debug=False)
jwt = JWTManager()


DEFAULT_ORIGINS = "https://www.lufihome.cz,https://lufihome.cz"


def _allowed_origins():
    """Origins (scheme://host[:port]) allowed to use the API with credentials."""
    value = os.environ.get('CORS_ORIGINS', DEFAULT_ORIGINS)
    return [o.strip().rstrip('/') for o in value.split(',') if o.strip()]


def create_app():

    # Initialize flask app
    app = Flask(__name__, static_folder=None)
    # Only our own site may call the API and Socket.IO with the login cookies.
    origins = _allowed_origins()
    CORS(app, supports_credentials=True, origins=origins)
    # Secrets come from the environment (see .env.example), never from the code
    app.config['SECRET_KEY'] = os.environ['FLASK_SECRET_KEY']
    app.config["JWT_COOKIE_SECURE"] = True
    app.config["JWT_TOKEN_LOCATION"] = ["headers", "cookies"]
    app.config['JWT_ACCESS_CSRF_HEADER_NAME'] = "X-CSRF-TOKEN"
    app.config['JWT_CSRF_IN_COOKIES'] = True
    app.config["JWT_SECRET_KEY"] = os.environ['JWT_SECRET_KEY']
    app.config["JWT_ACCESS_TOKEN_EXPIRES"] = timedelta(minutes=90)
    # Persistent login: a long-lived refresh token renews the access token.
    # Every refresh issues a new one, so 90 days count from the last visit.
    app.config["JWT_REFRESH_TOKEN_EXPIRES"] = timedelta(days=90)
    app.config["JWT_REFRESH_COOKIE_PATH"] = "/api/auth/refresh"
    app.config["JWT_REFRESH_CSRF_HEADER_NAME"] = "X-CSRF-TOKEN"
    # cookies keep their expiry instead of ending with the browser session
    app.config["JWT_SESSION_COOKIE"] = False
    app.config['JWT_COOKIE_CSRF_PROTECT'] = True
    # Lax: a foreign page cannot send the login cookies with its own requests
    # (the API and the app are both on lufihome.cz, so it is the same site)
    app.config["JWT_COOKIE_SAMESITE"] = "Lax"
    app.config["JWT_COOKIE_DOMAIN"] = ".lufihome.cz"
    # app.config['JWT_ACCESS_COOKIE_PATH'] = '/'

    socketio.init_app(app, cors_allowed_origins=origins)
    jwt.init_app(app)

    with app.app_context():
        # from .areas import areas
        from .auth import auth
        from .alarm import alarm
        from .system import system
        from .camera.camera import camera
        from .push.push import push
        from .events.events import events
        # # from . import SocketIO_events
        # # Registering web Blueprints
        app.register_blueprint(auth)
        app.register_blueprint(alarm)
        app.register_blueprint(system)
        app.register_blueprint(camera)
        app.register_blueprint(push)
        app.register_blueprint(events)
    return app
