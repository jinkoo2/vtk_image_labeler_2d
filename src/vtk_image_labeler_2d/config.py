import os


#################
# ENV load .env file
from dotenv import load_dotenv
load_dotenv()

def get_config():

    # log_dir / temp_dir come from .env. Defaults keep CI and frozen builds runnable.
    log_dir = os.getenv('log_dir') or '_logs'
    temp_dir = os.getenv('temp_dir') or '_temp'
    os.makedirs(log_dir, exist_ok=True)
    os.makedirs(temp_dir, exist_ok=True)

    ret = {
        'log_dir': log_dir,
        'temp_dir': temp_dir,
        'nnunet_server_urls': get_nnunet_server_urls(),
        'nnunet_server_url': get_nnunet_server_url(),
    }

    print('get_config().return=', ret)

    return ret


_DEFAULT_NNUNET_SERVER_URLS = ["http://127.0.0.1:8000"]
_selected_nnunet_server_url = None


def get_nnunet_server_urls(cfg=None):
    raw = os.getenv("nnunet_server_url") or os.getenv("nnunet_server_urls") or ""
    urls = [part.strip().rstrip("/") for part in raw.replace(";", ",").split(",") if part.strip()]
    return urls or list(_DEFAULT_NNUNET_SERVER_URLS)


def get_nnunet_server_url(cfg=None):
    urls = get_nnunet_server_urls(cfg)
    if _selected_nnunet_server_url and _selected_nnunet_server_url in urls:
        return _selected_nnunet_server_url
    return urls[0]


def set_nnunet_selected_server_url(url, persist=True):
    global _selected_nnunet_server_url
    _selected_nnunet_server_url = str(url or "").strip().rstrip("/")
    return _selected_nnunet_server_url


def default_registration_url(keycloak_url="", realm=""):
    return "https://login.apps.myphysics.net/realms/myphysics/account/"
