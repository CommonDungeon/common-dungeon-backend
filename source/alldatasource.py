from firebase_admin import db


def get_all_data():
    print('getting all data')
    data = db.reference('/').get()
    print(f'got all data')
    return data
