from flask import Flask
from flask_cors import CORS
from authlib.integrations.flask_client import OAuth
from datetime import timedelta
from dotenv import load_dotenv
from flask_socketio import SocketIO
import os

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

# Import and thus initialize requests.
# noinspection PyUnresolvedReferences
from request import home, magicshoprequests, authorizationrequests, charactersrequests, testbotcommunicationrequest,\
    channelsrequests, logsrequests, playertokenrequests, inventoryrequests, itemrequests, postsrequests,\
    rolespermissionsrequests, staticshoprequests, consolerequests, abdatetimerequests


def init_flask():
    # Mark: Test VS Prod environment zone. #
    socketio.run(app, host='0.0.0.0', port=8081)
