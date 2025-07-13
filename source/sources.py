import firebase
from dotenv import load_dotenv
from source import magicshopsource, authorizationsource, playerssource, channelssource, logssource, itemssource, \
    consolesource, postssource, rolepermissionssourse, staticshopsource, backupsource
import os


def init_sources():
    load_dotenv()
    project_url = str(os.getenv('FIREBASE_PROJECT'))
    firebase.init_firebase(project_url)
    # Mark: Test VS Prod environment zone. #
    is_test = True
    magicshopsource.init_shop_source(is_test)
    itemssource.init_items_source(is_test)
    playerssource.init_players_source(is_test)
    consolesource.init_console_source(is_test)
    postssource.init_posts_source(is_test)
    authorizationsource.init_authorization_source(is_test)
    channelssource.init_channels_source(is_test)
    logssource.init_logs_source(is_test)
    rolepermissionssourse.init_role_permissions_source(is_test)
    staticshopsource.init_static_shop_source(is_test)
    backupsource.init_static_shop_source(is_test)
