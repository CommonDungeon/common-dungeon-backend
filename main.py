from gevent import monkey
# Call monkey.patch_all() as early as possible to fix thread handling.
monkey.patch_all()

from request import flaskbase
from source import sources
from controller import pcloudbackup
from config.environment import EnvironmentConfig


if __name__ == '__main__':
    sources.init_sources()

    if EnvironmentConfig.should_enable_backup():
        flaskbase.socketio.start_background_task(pcloudbackup.launch_periodic_backup)

    flaskbase.init_flask()
