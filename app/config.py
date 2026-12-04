import os
import secrets
from datetime import timedelta
from dotenv import load_dotenv

# Lokasi folder aplikasi & root proyek
BASE_DIR = os.path.abspath(os.path.dirname(__file__))
PROJECT_ROOT = os.path.dirname(BASE_DIR)

load_dotenv(os.path.join(PROJECT_ROOT, '.env'))

# Buat folder instance di dalam folder proyek PKM
INSTANCE_PATH = os.path.join(PROJECT_ROOT, 'instance')
os.makedirs(INSTANCE_PATH, exist_ok=True)

# Path absolut file database SQLite
DB_PATH = os.path.join(INSTANCE_PATH, 'pkm_sdit.db').replace('\\', '/')


def _get_or_create_secret_key():
    """Ambil SECRET_KEY dari .env, atau buat kunci acak persisten di folder instance."""
    env_key = os.getenv('SECRET_KEY', '').strip()
    if env_key and env_key != 'default_secret_key':
        return env_key

    key_file = os.path.join(INSTANCE_PATH, '.secret_key')
    if os.path.exists(key_file):
        with open(key_file, 'r', encoding='utf-8') as f:
            saved_key = f.read().strip()
            if saved_key:
                return saved_key

    new_key = secrets.token_hex(32)
    with open(key_file, 'w', encoding='utf-8') as f:
        f.write(new_key)
    return new_key


class Config:
    SECRET_KEY = _get_or_create_secret_key()
    PERMANENT_SESSION_LIFETIME = timedelta(days=7)

    # Keamanan cookie sesi browser
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    SESSION_COOKIE_SECURE = os.getenv('SESSION_COOKIE_SECURE', 'False').lower() in ('true', '1', 'yes')

    # Konfigurasi database (mendukung override DATABASE_URL di .env)
    SQLALCHEMY_DATABASE_URI = os.getenv('DATABASE_URL') or f"sqlite:///{DB_PATH}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    SQLALCHEMY_ENGINE_OPTIONS = {
        "connect_args": {"timeout": 15}
    }

    # Batas maksimal ukuran upload request (16 MB)
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024