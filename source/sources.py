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

    prefix = EnvironmentConfig.get_firebase_prefix()
    magicshopsource.init_shop_source(prefix)
    itemssource.init_items_source()
    playerssource.init_players_source(prefix)
    consolesource.init_console_source(prefix)
    postssource.init_posts_source(prefix)
    authorizationsource.init_authorization_source(prefix)
    channelssource.init_channels_source(prefix)
    rolessource.init_roles_source(prefix)
    logssource.init_logs_source(prefix)
    rolepermissionssourse.init_role_permissions_source(prefix)
    staticshopsource.init_static_shop_source(prefix)
    backupsource.init_static_shop_source(prefix)
