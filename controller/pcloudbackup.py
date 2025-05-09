from source import alldatasource
import json
from dotenv import load_dotenv
import os
from pcloud import PyCloud
from datetime import datetime
import gevent

load_dotenv()

pc = PyCloud(os.getenv('PCLOUD_USER'), os.getenv('PCLOUD_PASS'), endpoint='eapi')


def get_all_data_blob():
    return json.dumps(alldatasource.get_all_data(), indent=2, ensure_ascii=False).encode()


def upload_all_data():
    blob = get_all_data_blob()
    file_name = f"{datetime.now().strftime('%Y_%m_%d_%H_%M_%S')}_firebase_backup_all_data.json"
    pc.uploadfile(
        data=blob,
        filename=file_name,
        path='/DnD/common_dnd/development/bot_firebase_backup'
    )


def launch_periodic_backup():
    while True:
        # noinspection PyBroadException
        try:
            upload_all_data()
        except Exception:
            print('pCloud backup failed.')
        gevent.sleep(24 * 60 * 60)  # every 24 hours
