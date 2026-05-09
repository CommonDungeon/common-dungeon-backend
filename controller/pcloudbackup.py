from source import alldatasource
import json
from dotenv import load_dotenv
import os
from pcloud import PyCloud
import gevent
from source import backupsource
from datetime import datetime, timedelta

load_dotenv()


def get_all_data_blob():
    return json.dumps(alldatasource.get_all_data(), indent=2, ensure_ascii=False).encode()


def upload_all_data():
    pc = PyCloud(os.getenv('PCLOUD_USER'), os.getenv('PCLOUD_PASS'), endpoint='eapi')
    blob = get_all_data_blob()
    file_name = f"{datetime.now().strftime('%Y_%m_%d_%H_%M_%S')}_firebase_backup_all_data.json"
    pc.uploadfile(
        data=blob,
        filename=file_name,
        path='/DnD/common_dnd/development/bot_firebase_backup'
    )


def launch_periodic_backup():
    print('Starting periodic backup.')
    while True:
        # noinspection PyBroadException
        try:
            last_backup = backupsource.get_last_backup()
            if not last_backup:
                print('Last backup timestamp not found.')
            last_plus_24_hours = last_backup + timedelta(hours=24) if last_backup else datetime.now()
            now = datetime.now()
            if last_plus_24_hours < now:
                print('The backup has happened more than 24 hours ago. Launch new backup.')
                upload_all_data()
                backupsource.set_last_backup_timestamp_now()
                gevent.sleep(24 * 60 * 60)  # every 24 hours
            else:
                difference = last_plus_24_hours - now
                remaining_seconds = difference.total_seconds()
                print(f'Remaining seconds before next backup: {remaining_seconds}.')
                gevent.sleep(remaining_seconds)
        except Exception:
            print('pCloud backup failed.')
            gevent.sleep(24 * 60 * 60)  # every 24 hours
