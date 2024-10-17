from gevent import monkey
# Call monkey.patch_all() as early as possible to fix thread handling.
monkey.patch_all()

from request.flaskbase import app
import firebase
from source import itemssource, magicshopsource, channelssource, playerssource, staticshopsource, postssource, \
    consolesource, rolepermissionssourse
import os
from flask import jsonify, request, Response
import time
import queue
from gevent.pywsgi import WSGIServer
from dotenv import load_dotenv

# Import requests.
# noinspection PyUnresolvedReferences
from request import magicshoprequests


test_data_queue = queue.Queue()


@app.route('/')
def test_home():
    return "Hello, this is the Flask backend!"


@app.route('/data', methods=['GET'])
def test_get_data():
    return jsonify({"message": "This is data from the Flask backend!"})


@app.route('/post', methods=['POST'])
def test_post_data():
    data = request.json
    return jsonify({"received_data": data})


@app.route('/stream')
def test_stream():
    print('test_stream')

    def event_stream():
        print('event_stream')
        while True:
            print('while True:')
            data = test_data_queue.get()
            print('test_data_queue.get()')
            yield f"data: {data}\n\n"
    return Response(event_stream(), mimetype="text/event-stream")


@app.route('/update')
def update_data():
    print('Update')
    test_data_queue.put(f"New update at {time.ctime()}\n")
    return {"update_response": "Update added to queue!"}


def init_sources(is_test: bool):
    project_url = str(os.getenv('FIREBASE_PROJECT'))
    firebase.init_firebase(project_url)
    itemssource.init_items_source(is_test)
    magicshopsource.init_shop_source(is_test)
    channelssource.init_channels_source(is_test)
    playerssource.init_players_source(is_test)
    staticshopsource.init_static_shop_source(is_test)
    postssource.init_posts_source(is_test)
    consolesource.init_console_source(is_test)
    rolepermissionssourse.init_role_permissions_source(is_test)


load_dotenv()

if __name__ == '__main__':
    is_test = True
    init_sources(is_test)
    http_server = WSGIServer(('0.0.0.0', 8081), app)
    http_server.serve_forever()
