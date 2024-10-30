FROM python:3.9

WORKDIR /app

COPY . .

RUN python3 -m pip install --upgrade pip
RUN python3 -m pip install -U python-dotenv firebase_admin gevent Flask flask-cors authlib requests

EXPOSE 8080

CMD python -u ./main.py