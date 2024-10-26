import firebase
from dotenv import load_dotenv
from source import magicshopsource
import os


def init_sources():
    load_dotenv()
    project_url = str(os.getenv('FIREBASE_PROJECT'))
    firebase.init_firebase(project_url)
    is_test = False
    magicshopsource.init_shop_source(is_test)
