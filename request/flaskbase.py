from flask import Flask
from flask_cors import CORS
from authlib.integrations.flask_client import OAuth
from datetime import timedelta
from dotenv import load_dotenv
from flask_socketio import SocketIO
import os
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from request import requestutils
import hashlib

prod_web_endpoint = 'https://commondnd.com/'
dev_web_endpoint = 'http://localhost:3000/'
# Mark: Test VS Prod environment zone. #
web_endpoint = dev_web_endpoint

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY')
app.permanent_session_lifetime = timedelta(days=7)  # Session expires after 7 days
app.config['SESSION_PERMANENT'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'None'
app.config['SESSION_COOKIE_SECURE'] = True
oauth = OAuth(app)
CORS(app, supports_credentials=True, origins=["https://commondnd.com", "http://localhost:3000"], allow_headers=[
    "Content-Type", "Authorization"])
socketio = SocketIO(app, cors_allowed_origins=[
    "https://commondnd.com", "http://localhost:8081", "https://common-dnd-backend.fly.dev",
    "https://common-dnd-backend-test.fly.dev", "http://localhost:3000"],
                    async_mode="gevent")

dev_limiter_storage_uri = "memory://"
prod_limiter_storage_uri = os.getenv('REDIS_URI')
# Mark: Test VS Prod environment zone. #
limiter_storage_uri = dev_limiter_storage_uri


def _limiter_key_func() -> str:
    token = requestutils.extract_token()
    if token and requestutils.check_token(token):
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
    rolespermissionsrequests, staticshoprequests, consolerequests, abdatetimerequests


def init_flask():
    # Mark: Test VS Prod environment zone. #
    socketio.run(app, host='0.0.0.0', port=8081)
