from request.flaskbase import app, oauth, web_endpoint
import os
from flask import jsonify, redirect
from dotenv import load_dotenv
from source import authorizationsource
from request import requestutils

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
    redirect_uri = os.getenv("DISCORD_REDIRECT_URI")
    return discord.authorize_redirect(redirect_uri)


@app.route('/auth/discord/callback')
def callback():
    token = discord.authorize_access_token()  # Complete the OAuth2 flow.
    user = discord.get('https://discord.com/api/v10/users/@me').json()
    access_token = token['access_token']
    authorizationsource.add_session(
        auth_token=access_token,
        user_data={
            'id': user['id'],
            'username': user['username'],
            'global_name': user['global_name'],
            'avatar': user['avatar']
        }
    )
    return redirect(f'{web_endpoint}?token={access_token}')


@app.route('/api/user', methods=['GET'])
def get_user():
    token = requestutils.extract_token()
    if token:
        if requestutils.check_discord_token(token):
            user_data = authorizationsource.get_session(token)
            if user_data:
                return jsonify(user_data)
        else:
            authorizationsource.remove_session(token)
    return redirect(web_endpoint)


@app.route('/logout')
def logout():
    token = requestutils.extract_token()
    if token:
        authorizationsource.remove_session(token)
    return jsonify({"message": "Log out successful!"}), 200
