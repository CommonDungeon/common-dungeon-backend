from datetime import datetime
from flask import Response
from request.flaskbase import app
from request import requestutils
from controller import pcloudbackup


@app.route('/download_all_data', methods=['GET'])
def download_all_data():
    def download_all_data_action():
        blob = pcloudbackup.get_all_data_blob()
        file_name = f"{datetime.now().strftime('%Y_%m_%d_%H_%M_%S')}_firebase_backup_all_data.json"
        return Response(
            blob,
            mimetype='application/json',
            headers={'Content-Disposition': f'attachment; filename={file_name}'}
        )

    return requestutils.execute_backup_request(download_all_data_action)
