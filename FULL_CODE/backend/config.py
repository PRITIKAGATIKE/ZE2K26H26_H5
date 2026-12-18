import base64
import json
import os
import secrets
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent.parent
CODE_DIR = ROOT_DIR / "FULL_CODE"
DATA_DIR = ROOT_DIR / "data"
DEFAULT_DB_PATH = DATA_DIR / "processed" / "h5_comm.db"
RUNTIME_KEYS_PATH = DATA_DIR / "processed" / ".h5_runtime_keys.json"


def _load_or_create_runtime_keys() -> dict:
    """
    Keep runtime secrets out of source code.
    If environment variables are not provided, store generated keys in data/processed/.
    """
    RUNTIME_KEYS_PATH.parent.mkdir(parents=True, exist_ok=True)
    if RUNTIME_KEYS_PATH.exists():
        try:
            data = json.loads(RUNTIME_KEYS_PATH.read_text(encoding="utf-8"))
            if data.get("jwt_secret") and data.get("fernet_key"):
                return data
        except Exception:
            pass

    from cryptography.fernet import Fernet

    keys = {
        "jwt_secret": secrets.token_urlsafe(48),
        "fernet_key": Fernet.generate_key().decode("ascii"),
        "hmac_key": base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii"),
    }
    RUNTIME_KEYS_PATH.write_text(json.dumps(keys, indent=2), encoding="utf-8")
    return keys


class Settings:
    def __init__(self):
        runtime_keys = _load_or_create_runtime_keys()
        self.database_url: str = os.environ.get(
            "H5_DATABASE_URL",
            f"sqlite:///{DEFAULT_DB_PATH.as_posix()}",
        )
        self.jwt_secret: str = os.environ.get("H5_SECRET_KEY") or runtime_keys["jwt_secret"]
        self.fernet_key: str = os.environ.get("H5_ENCRYPTION_KEY") or runtime_keys["fernet_key"]
        self.hmac_key: str = os.environ.get("H5_HMAC_KEY") or runtime_keys.get("hmac_key") or runtime_keys["jwt_secret"]
        self.token_ttl_minutes: int = int(os.environ.get("H5_TOKEN_TTL_MINUTES", "720"))
        self.load_ai_on_startup: bool = os.environ.get("H5_LOAD_AI_ON_STARTUP", "false").lower() == "true"
        self.max_attachment_bytes: int = int(os.environ.get("H5_MAX_ATTACHMENT_BYTES", str(2 * 1024 * 1024)))
        self.dev_default_pin: str = os.environ.get("H5_DEV_DEFAULT_PIN", "1234")


settings = Settings()
