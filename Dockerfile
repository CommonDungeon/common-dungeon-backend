FROM python:3.12.6

WORKDIR /app

COPY . .

RUN python3 -m pip install --upgrade pip
RUN python3 -m pip install -U python-dotenv firebase_admin gevent gevent-websocket Flask flask-cors flask-socketio authlib requests pcloud Flask-Limiter[redis] "SQLAlchemy>=2.0,<2.1"

EXPOSE 8080

CMD python -u ./main.py