from flask import Flask
from gevent.pywsgi import WSGIServer

app = Flask(__name__)


def init_flask():
    http_server = WSGIServer(('0.0.0.0', 8080), app)
    http_server.serve_forever()
