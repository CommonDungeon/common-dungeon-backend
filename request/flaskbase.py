from flask import Flask, jsonify, request
from flask_cors import CORS
from authlib.integrations.flask_client import OAuth
from datetime import timedelta
from dotenv import load_dotenv
from flask_socketio import SocketIO
import os
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from werkzeug.exceptions import RequestEntityTooLarge
from request import requestutils
import hashlib
from config.environment import EnvironmentConfig

web_endpoint = EnvironmentConfig.get_web_endpoint()

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY')
app.permanent_session_lifetime = timedelta(days=7)  # Session expires after 7 days
app.config['SESSION_PERMANENT'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'None'
app.config['SESSION_COOKIE_SECURE'] = True
# A larger body is refused with 413 before anything parses it. Only a backstop against
# absurd payloads: a route that knows its size sets request.max_content_length lower,
# as rulesrequests.py does.
app.config['MAX_CONTENT_LENGTH'] = 2 * 1024 * 1024
oauth = OAuth(app)
CORS(app, supports_credentials=True, origins=["https://commondnd.com", "http://localhost:3000"], allow_headers=[
    "Content-Type", "Authorization"])
# Saved before SocketIO puts its own middleware in front of it.
flask_wsgi_app = app.wsgi_app
socketio = SocketIO(app, cors_allowed_origins=[
    "https://commondnd.com", "http://localhost:8081", "https://common-dnd-backend.fly.dev",
    "https://common-dnd-backend-test.fly.dev", "http://localhost:3000"],
                    async_mode="gevent")

limiter_storage_uri = EnvironmentConfig.get_limiter_storage_uri()

# Still answered during maintenance: the home page shows that the app is alive, and the
# backups are taken while nothing else can change the data.
MAINTENANCE_ENDPOINTS = ('home', 'download_all_data', 'download_sqlite_backup')


def _refuse_during_maintenance():
    # OPTIONS passes, or the browser's CORS preflight would fail and hide the 503.
    if request.method != 'OPTIONS' and request.endpoint not in MAINTENANCE_ENDPOINTS:
        return jsonify({'message': 'Down for maintenance'}), 503


if EnvironmentConfig.is_maintenance_mode():
    # Registered before the Limiter below, whose key function asks Discord about the token.
    app.before_request(_refuse_during_maintenance)
    # SocketIO's middleware answers /socket.io/ before Flask sees the request. Without it,
    # Flask refuses a new connection like any other request, and the clients keep retrying.
    # After a refusal by a 'connect' handler, the website would stay disconnected until a reload.
    app.wsgi_app = flask_wsgi_app


@app.errorhandler(RequestEntityTooLarge)
def _request_entity_too_large(error):
    # JSON like every other error response, instead of Werkzeug's HTML page.
    return jsonify({'message': f"The request body is larger than {request.max_content_length} bytes."}), 413


def _limiter_key_func() -> str:
    token = requestutils.extract_token()
    # check_token sends the token to Discord, which must not get the backup password.
    if token and not requestutils.check_backup_password(token) and requestutils.check_token(token):
        return hashlib.sha1(token.encode()).hexdigest()
    return get_remote_address()


def _limiter_default_limits() -> str:
    token = requestutils.extract_token()
    if token and requestutils.check_bot_secret(token):
        return "5000 per hour"
    return "600 per hour"


limiter = Limiter(
    _limiter_key_func,
    app=app,
    default_limits=[_limiter_default_limits],
    meta_limits=["3 per hour"],
    storage_uri=limiter_storage_uri,
    headers_enabled=True
)


# Import and thus initialize requests.
# noinspection PyUnresolvedReferences
from request import home, magicshoprequests, authorizationrequests, charactersrequests, testbotcommunicationrequest,\
    channelsrequests, logsrequests, playertokenrequests, inventoryrequests, itemrequests, postsrequests,\
    rolespermissionsrequests, staticshoprequests, consolerequests, abdatetimerequests, rolesrequests,\
    backuprequests, rulesrequests


def init_flask():
    socketio.run(app, host='0.0.0.0', port=8080)
