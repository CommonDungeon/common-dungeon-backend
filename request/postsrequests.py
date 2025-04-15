from request.flaskbase import app
from flask import request, jsonify
from request import requestutils
from source import postssource


@app.route('/get_posts', methods=['GET'])
def get_posts():
    def get_posts_action(token):
        post_section_id = request.args.get('post_section_id', '')
        if not post_section_id:
            return jsonify({'message': 'post_section_id not provided.'}), 417
        try:
            post_data = postssource.get_posts(post_section_id)
            return jsonify(post_data), 200
        except KeyError:
            return jsonify({'message': f"No post found for id {post_section_id}."}), 404
    return requestutils.execute_regular_request(get_posts_action)


@app.route('/get_all_posts', methods=['GET'])
def get_all_posts():
    def get_all_posts_action(token):
        posts = postssource.get_all_posts()
        return jsonify(posts), 200
    return requestutils.execute_regular_request(get_all_posts_action)


@app.route('/update_in_posts', methods=['POST'])
def update_in_posts():
    def update_in_posts_action():
        request_json = request.json
        posts_data = request_json.get('posts_data')
        if posts_data is None:
            return jsonify({'message': 'Posts data not provided.'}), 417
        postssource.update_in_posts(posts_data)
        return jsonify({'message': 'Posts updated successfully.'}), 200
    return requestutils.execute_admin_request(update_in_posts_action)
