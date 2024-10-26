# from request.flaskbase import app
# from flask import jsonify, request, Response
# import time
# import queue
#
# test_data_queue = queue.Queue()
#
#
# @app.route('/')
# def test_home():
#     return "Hello, this is the Flask backend!"
#
#
# @app.route('/data', methods=['GET'])
# def test_get_data():
#     return jsonify({"message": "This is data from the Flask backend!"})
#
#
# @app.route('/post', methods=['POST'])
# def test_post_data():
#     data = request.json
#     return jsonify({"received_data": data})
#
#
# @app.route('/stream')
# def test_stream():
#     print('test_stream')
#
#     def event_stream():
#         print('event_stream')
#         while True:
#             print('while True:')
#             data = test_data_queue.get()
#             print('test_data_queue.get()')
#             yield f"data: {data}\n\n"
#     return Response(event_stream(), mimetype="text/event-stream")
#
#
# @app.route('/update')
# def update_data():
#     print('Update')
#     test_data_queue.put(f"New update at {time.ctime()}\n")
#     return {"update_response": "Update added to queue!"}
