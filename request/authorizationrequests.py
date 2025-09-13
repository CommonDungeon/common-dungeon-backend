from request.flaskbase import app, oauth, web_endpoint
import os
from flask import jsonify, redirect, request
from dotenv import load_dotenv
from controller import authorization
from request import requestutils
from typing import Optional
from model.session import Session
from provider import charactersprovider
from config.environment import EnvironmentConfig
import requests

load_dotenv()

client_id = os.getenv("DISCORD_CLIENT_ID")
client_secret = os.getenv("DISCORD_CLIENT_SECRET")

discord = oauth.register(
    name='discord',
    client_id=client_id,
    client_secret=client_secret,
    authorize_url="https://discord.com/api/oauth2/authorize",
    access_token_url="https://discord.com/api/oauth2/token",
    client_kwargs={"scope": "identify"},
)


@app.route('/login')
def login():
    redirect_uri = EnvironmentConfig.get_discord_redirect_uri()
    return discord.authorize_redirect(redirect_uri)


@app.route('/auth/discord/callback')
def callback():
    token = discord.authorize_access_token()  # Complete the OAuth2 flow.
    user = discord.get('https://discord.com/api/v10/users/@me').json()
    access_token = token['access_token']
    authorization.add_session(
        session=Session.from_json(auth_token=access_token, player_session_data_json=user)
    )
    return redirect(f'{web_endpoint}?token={access_token}')


@app.route('/api/user', methods=['GET'])
def get_user():
    token = requestutils.extract_token()
    if token:
        if requestutils.check_discord_token(token):
            session: Optional[Session] = authorization.get_session(token)
            if session:
                if charactersprovider.get_player(session.player_session_data.player_id):
                    user_data = session.to_json_without_token()
                    return jsonify(user_data)
                else:
                    return jsonify({'message': 'Not a registered player.'}), 412
            else:
                return jsonify({'message': 'Session not found'}), 401
        else:
            authorization.remove_session(token)
            return jsonify({'message': 'Token expired.'}), 498
    return jsonify({'message': 'No token found'}), 401


@app.route('/is_admin')
def is_admin_check():
    def is_admin_action():
        return jsonify({'is_admin': True}), 200
    return requestutils.execute_admin_request(is_admin_action)


@app.route('/is_at_least_moderator')
def is_at_least_moderator():
    def is_at_least_moderator_action():
        return jsonify({'is_at_least_moderator': True}), 200
    return requestutils.execute_moderator_request(is_at_least_moderator_action)


@app.route('/auth/code', methods=['POST'])
def android_oauth():
    data = request.get_json()
    if not data or 'code' not in data or 'code_verifier' not in data:
        return jsonify({'message': 'Missing required fields: code and code_verifier'}), 400

    auth_code = data['code']
    code_verifier = data['code_verifier']
    redirect_uri = data['redirect_uri']

    token_data = {
        'grant_type': 'authorization_code',
        'code': auth_code,
        'code_verifier': code_verifier,
        'redirect_uri': redirect_uri
    }

    try:
        token_response = requests.post(
            'https://discord.com/api/oauth2/token',
            data=token_data,
            headers={'Content-Type': 'application/x-www-form-urlencoded'},
            auth=(client_id, client_secret)
        )

        if token_response.status_code != 200:
            return jsonify(
                {
                    'message': 'Failed to exchange authorization code.',
                    'token_response_code': f'{token_response.status_code}',
                    'token_response_reason': f'{token_response.reason}',
                    'token_response_text': f'{token_response.text}',
                    'auth_code_from_client': auth_code,
                    'code_verifier_from_client': code_verifier
                }
            ), 400

        token_info = token_response.json()
        access_token = token_info['access_token']
        scope = token_info.get('scope', '')

        if scope != 'identify':
            return jsonify({'message': 'Invalid scope. Only "identify" scope is allowed'}), 400

        user_response = requests.get(
            'https://discord.com/api/v10/users/@me',
            headers={'Authorization': f'Bearer {access_token}'}
        )

        if user_response.status_code != 200:
            return jsonify({'message': 'Failed to get user info'}), 400

        user = user_response.json()

        authorization.add_session(
            session=Session.from_json(auth_token=access_token, player_session_data_json=user)
        )

        return jsonify({'access_token': access_token}), 200

    except Exception as e:
        return jsonify({'message': 'OAuth flow failed'}), 500


@app.route('/logout')
def logout():
    token = requestutils.extract_token()
    if token:
        authorization.remove_session(token)
    return jsonify({"message": "Log out successful!"}), 200
