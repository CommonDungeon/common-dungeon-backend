from source import alldatasource
import json
from dotenv import load_dotenv
import os
from pcloud import PyCloud
import gevent
import traceback
from source import backupsource
from datetime import datetime, timedelta
from config.environment import EnvironmentConfig
from db import database

load_dotenv()

# Prod's folder, which has held its daily backups since December 2024.
PROD_BACKUP_FOLDER = '/DnD/common_dnd/development/bot_firebase_backup'


def get_backup_folder():
    """The pCloud folder this environment's backups go to.

    Test and dev upload to folders of their own next to prod's (…_test, …_dev), so a
    backup from them never sits among prod's.
    """
    if EnvironmentConfig.is_prod():
        return PROD_BACKUP_FOLDER
    return f'{PROD_BACKUP_FOLDER}_{EnvironmentConfig.CURRENT_ENV.value}'


def _timestamp(moment: datetime):
    return moment.strftime('%Y_%m_%d_%H_%M_%S')


def firebase_backup_file_name(moment: datetime):
    return f'{_timestamp(moment)}_firebase_backup_all_data.json'


def sqlite_backup_file_name(moment: datetime):
    return f'{_timestamp(moment)}_sqlite_backup_{os.path.basename(EnvironmentConfig.get_database_path())}'


def get_all_data_blob():
    return json.dumps(alldatasource.get_all_data(), indent=2, ensure_ascii=False).encode()


def get_sqlite_backup_blob():
    return database.backup_bytes()


def _connect_to_pcloud():
    # pCloud's API stopped accepting email and password in May 2026, which ended the
    # backups. An OAuth2 access token works, and the library sends it as access_token.
    access_token = os.getenv('PCLOUD_ACCESS_TOKEN')
    if not access_token:
        raise RuntimeError('PCLOUD_ACCESS_TOKEN is not set.')
    return PyCloud('', access_token, endpoint='eapi', oauth2=True)


def _checked(response, action):
    # The library returns pCloud's answer as it is. A refused token or a missing folder
    # comes back as {"result": <non-zero>, "error": "..."}, not as an exception.
    if response.get('result') != 0:
        raise RuntimeError(f'pCloud refused {action}: result {response.get("result")}, {response.get("error")}')
    return response


def _upload(pcloud, folder, file_name, blob):
    # nopartial: pCloud drops a file whose upload broke off, instead of keeping the part.
    response = _checked(
        pcloud.uploadfile(data=blob, filename=file_name, path=folder, nopartial=1),
        f'uploading {file_name}'
    )
    stored_sizes = [metadata.get('size') for metadata in response.get('metadata', [])]
    if stored_sizes != [len(blob)]:
        raise RuntimeError(f'pCloud stored {file_name} with sizes {stored_sizes}, not {len(blob)} bytes.')


def upload_backup():
    """Upload a Firebase dump and a copy of the SQLite database to pCloud, under one timestamp.

    The database is copied after the Firebase read: every SQLite row that Firebase data
    references was created before that data was written, so it's in the copy too.
    """
    moment = datetime.now()
    firebase_blob = get_all_data_blob()
    sqlite_blob = get_sqlite_backup_blob()
    folder = get_backup_folder()
    pcloud = _connect_to_pcloud()
    _checked(pcloud.createfolderifnotexists(path=folder), f'creating {folder}')
    files = [(firebase_backup_file_name(moment), firebase_blob), (sqlite_backup_file_name(moment), sqlite_blob)]
    for file_name, blob in files:
        _upload(pcloud, folder, file_name, blob)
    print(f'Backup uploaded to pCloud {folder}: ' + ', '.join(f'{name} ({len(blob)} bytes)' for name, blob in files))
    return {'folder': folder, 'files': [{'name': name, 'size': len(blob)} for name, blob in files]}


def redact(text):
    """text without the pCloud token, so it can be logged or sent.

    The library sends the token in the URL of GET requests, and an HTTP error's message
    includes that URL.
    """
    access_token = os.getenv('PCLOUD_ACCESS_TOKEN')
    return text.replace(access_token, '<PCLOUD_ACCESS_TOKEN>') if access_token else text


def describe_failure():
    """The exception being handled, with its traceback, safe to log."""
    return redact(traceback.format_exc())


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
                upload_backup()
                backupsource.set_last_backup_timestamp_now()
                gevent.sleep(24 * 60 * 60)  # every 24 hours
            else:
                difference = last_plus_24_hours - now
                remaining_seconds = difference.total_seconds()
                print(f'Remaining seconds before next backup: {remaining_seconds}.')
                gevent.sleep(remaining_seconds)
        except Exception:
            print(f'pCloud backup failed:\n{describe_failure()}')
            gevent.sleep(24 * 60 * 60)  # every 24 hours
