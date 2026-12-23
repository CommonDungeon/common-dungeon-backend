import os
from enum import Enum
from dotenv import load_dotenv

load_dotenv()


class Environment(Enum):
    DEV = "dev"
    TEST = "test"
    PROD = "prod"


class EnvironmentConfig:
    """
    Centralized environment configuration manager.
    
    To switch environments, simply change the CURRENT_ENV variable below.
    """
    
    # ====== ENVIRONMENT SWITCH ======
    # Change this to switch between environments:
    # Environment.DEV   - Development (local)
    # Environment.TEST  - Test deployment 
    # Environment.PROD  - Production deployment
    CURRENT_ENV = Environment.DEV
    # =================================
    
    @classmethod
    def is_dev(cls) -> bool:
        return cls.CURRENT_ENV == Environment.DEV
    
    @classmethod
    def is_test(cls) -> bool:
        return cls.CURRENT_ENV == Environment.TEST
        
    @classmethod
    def is_prod(cls) -> bool:
        return cls.CURRENT_ENV == Environment.PROD
    
    @classmethod
    def get_web_endpoint(cls) -> str:
        if cls.is_prod():
            return 'https://commondnd.com/'
        else:  # dev or test
            return 'http://localhost:3000/'
    
    @classmethod
    def get_limiter_storage_uri(cls) -> str:
        if cls.is_prod():
            return os.getenv('REDIS_URI')
        else:  # dev or test
            return "memory://"
    
    @classmethod
    def get_discord_redirect_uri(cls) -> str:
        if cls.is_prod():
            return os.getenv("DISCORD_REDIRECT_URI")
        elif cls.is_test():
            return os.getenv("DEV_DISCORD_REDIRECT_URI")
        else:
            return os.getenv("LOCAL_DISCORD_REDIRECT_URI")
    
    @classmethod
    def get_bot_secret_env_key(cls) -> str:
        if cls.is_prod():
            return "DISCORD_BOT_SECRET"
        else:  # dev or test
            return "TEST_DISCORD_BOT_SECRET"
    
    @classmethod
    def should_enable_backup(cls) -> bool:
        return cls.is_prod()

    @classmethod
    def is_maintenance_mode(cls) -> bool:
        return os.getenv('MAINTENANCE_MODE') == '1'
    
    @classmethod
    def get_firebase_prefix(cls) -> str:
        """Firebase path that holds the current environment's data. Prod's is the root."""
        if cls.is_prod():
            return ""
        elif cls.is_test():
            return "/test"
        else:
            return "/dev"

    @classmethod
    def get_database_path(cls) -> str:
        """Absolute path of the SQLite database file for the current environment.

        Unlike the Firebase sources, the environments do not share one store behind
        path prefixes: test and prod are separate Fly apps with separate volumes, so
        their databases are already physically separate files.

        The path is always absolute. A relative path would silently write to the
        container rootfs instead of the mounted volume, and be lost on every deploy.
        """
        if cls.is_dev():
            repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            return os.path.join(repo_root, 'data', 'commondnd.db')
        return '/data/commondnd.db'
