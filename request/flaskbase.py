from flask import Flask
from gevent.pywsgi import WSGIServer

app = Flask(__name__)

# Import and thus initialize requests.
# noinspection PyUnresolvedReferences
from request import home, magicshoprequests
# noinspection PyUnresolvedReferences


def init_flask():
    http_server = WSGIServer(('0.0.0.0', 8080), app)
    http_server.serve_forever()
