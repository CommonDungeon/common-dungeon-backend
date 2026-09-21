import firebase
from dotenv import load_dotenv
from source import magicshopsource, authorizationsource, playerssource, channelssource, logssource, itemssource, \
    consolesource, postssource, rolepermissionssourse, staticshopsource, backupsource, rolessource
import os
from config.environment import EnvironmentConfig
from db import database


def init_sources():
    load_dotenv()

    # First, so a bad database path fails at startup instead of at the first request.
    # treesource itself has no init: the engine is a module-level global in db.database,
    # so there is nothing per-source to wire up (same as alldatasource).
    database.init_database()

    project_url = str(os.getenv('FIREBASE_PROJECT'))
    firebase.init_firebase(project_url)

    use_test_data = EnvironmentConfig.should_use_test_data_sources()
    magicshopsource.init_shop_source(use_test_data)
    itemssource.init_items_source(use_test_data)
    playerssource.init_players_source(use_test_data)
    consolesource.init_console_source(use_test_data)
    postssource.init_posts_source(use_test_data)
    authorizationsource.init_authorization_source(use_test_data)
    channelssource.init_channels_source(use_test_data)
    rolessource.init_roles_source(use_test_data)
    logssource.init_logs_source(use_test_data)
    rolepermissionssourse.init_role_permissions_source(use_test_data)
    staticshopsource.init_static_shop_source(use_test_data)
    backupsource.init_static_shop_source(use_test_data)
