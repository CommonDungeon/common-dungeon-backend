from gevent import monkey
# Call monkey.patch_all() as early as possible to fix thread handling.
monkey.patch_all()

from request import flaskbase
from source import sources
from controller import pcloudbackup


if __name__ == '__main__':
    sources.init_sources()
    # Mark: Test VS Prod environment zone. #
    # flaskbase.socketio.start_background_task(pcloudbackup.launch_periodic_backup)
    flaskbase.init_flask()
