from gevent import monkey
# Call monkey.patch_all() as early as possible to fix thread handling.
monkey.patch_all()

from request import flaskbase
from source import sources


if __name__ == '__main__':
    sources.init_sources()
    flaskbase.init_flask()
