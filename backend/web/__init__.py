from flask import Flask
from flask_socketio import SocketIO
from flask_cors import CORS
from flask_jwt_extended import JWTManager
from datetime import timedelta
import os
# None, async_mode='eventlet', cors_allowed_origins="*", message_queue='redis://'

socketio = SocketIO(None, cors_allowed_origins="*",
                    async_mode='gevent', debug=False)
jwt = JWTManager()


def create_app():

    # Initialize flask app
    app = Flask(__name__, static_folder=None)
    CORS(app, supports_credentials=True)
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
    app.config["JWT_COOKIE_SAMESITE"] = "None"
    app.config["JWT_COOKIE_DOMAIN"] = ".lufihome.cz"
    # app.config['JWT_ACCESS_COOKIE_PATH'] = '/'

    socketio.init_app(app)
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
