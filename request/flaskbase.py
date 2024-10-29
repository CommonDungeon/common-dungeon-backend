from flask import Flask
from flask_cors import CORS
from gevent.pywsgi import WSGIServer

app = Flask(__name__)
CORS(app, origins=["https://commondnd.com"])

# Import and thus initialize requests.
# noinspection PyUnresolvedReferences
from request import home, magicshoprequests


def init_flask():
    http_server = WSGIServer(('0.0.0.0', 8080), app)
    http_server.serve_forever()
