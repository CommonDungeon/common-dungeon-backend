from flask import Flask
from flask_cors import CORS
from gevent.pywsgi import WSGIServer
from authlib.integrations.flask_client import OAuth
from datetime import timedelta
from dotenv import load_dotenv
import os

prod_web_endpoint = 'https://commondnd.com/'
dev_web_endpoint = 'http://localhost:3000/'
web_endpoint = prod_web_endpoint

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY')
app.permanent_session_lifetime = timedelta(days=7)  # Session expires after 7 days
app.config['SESSION_PERMANENT'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'None'
app.config['SESSION_COOKIE_SECURE'] = True
oauth = OAuth(app)
CORS(app, supports_credentials=True, origins=["https://commondnd.com"], allow_headers=["Content-Type", "Authorization"])

# Import and thus initialize requests.
# noinspection PyUnresolvedReferences
from request import home, magicshoprequests, authorizationrequests, charactersrequests, testbotcommunicationrequest,\
    channelsrequests


def init_flask():
    http_server = WSGIServer(('0.0.0.0', 8081), app)
    http_server.serve_forever()
