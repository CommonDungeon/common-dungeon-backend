from request.flaskbase import app, oauth
import os
from flask import jsonify, redirect, session
from dotenv import load_dotenv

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
    discord.authorize_access_token()  # Complete the OAuth2 flow.
    user = discord.get('https://discord.com/api/users/@me').json()
    session['user'] = {
        'id': user['id'],
        'username': user['username'],
        'global_name': user['global_name'],
        'avatar': user['avatar']
    }
    # You can save `user` info in your database or session here
    return redirect('https://commondnd.com/')


@app.route('/api/user', methods=['GET'])
def get_user():
    user = session.get('user')
    if user:
        return jsonify(user)
    return jsonify({"error": "User not logged in"}), 401


@app.route('/logout')
def logout():
    session.clear()
    return redirect("https://commondnd.com/")
