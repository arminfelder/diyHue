import os
import secrets

import logManager

logging = logManager.logger.get_logger(__name__)

KEY_FILE_NAME = "flask_secret.key"
KEY_BYTES = 32


def _read_key(key_path):
    try:
        with open(key_path, "r", encoding="utf-8") as key_file:
            return key_file.read().strip()
    except OSError:
        return ""


def _write_key(key_path, key):
    owner_read_write = 0o600
    descriptor = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, owner_read_write)
    with os.fdopen(descriptor, "w", encoding="utf-8") as key_file:
        key_file.write(key)
    os.chmod(key_path, owner_read_write)


def load_or_create_secret_key(config_dir):
    new_key = secrets.token_hex(KEY_BYTES)
    if not isinstance(config_dir, str):
        return new_key
    key_path = os.path.join(config_dir, KEY_FILE_NAME)
    stored_key = _read_key(key_path)
    if stored_key:
        return stored_key
    try:
        _write_key(key_path, new_key)
    except OSError as error:
        logging.warning("Session key not saved, web UI logins end at restart: " + str(error))
    return new_key
