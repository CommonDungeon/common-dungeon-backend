from datetime import datetime
from flask import Response, jsonify
from request.flaskbase import app
from request import requestutils
from controller import pcloudbackup


@app.route('/download_all_data', methods=['GET'])
def download_all_data():
    def download_all_data_action():
        blob = pcloudbackup.get_all_data_blob()
        file_name = pcloudbackup.firebase_backup_file_name(datetime.now())
        return Response(
            blob,
            mimetype='application/json',
            headers={'Content-Disposition': f'attachment; filename={file_name}'}
        )

    return requestutils.execute_backup_request(download_all_data_action)


@app.route('/download_sqlite_backup', methods=['GET'])
def download_sqlite_backup():
    def download_sqlite_backup_action():
        blob = pcloudbackup.get_sqlite_backup_blob()
        file_name = pcloudbackup.sqlite_backup_file_name(datetime.now())
        return Response(
            blob,
            mimetype='application/vnd.sqlite3',
            headers={'Content-Disposition': f'attachment; filename={file_name}'}
        )

    return requestutils.execute_backup_request(download_sqlite_backup_action)


@app.route('/upload_backup', methods=['POST'])
def upload_backup():
    def upload_backup_action():
        # noinspection PyBroadException
        try:
            uploaded = pcloudbackup.upload_backup()
        except Exception as error:
            # Caught here so the traceback Flask would log can't carry the pCloud token.
            print(f'Backup upload failed:\n{pcloudbackup.describe_failure()}')
            return jsonify({'message': f'The backup failed: {pcloudbackup.redact(str(error))}'}), 500
        return jsonify({'message': 'Backup uploaded.', **uploaded}), 200

    return requestutils.execute_backup_request(upload_backup_action)
