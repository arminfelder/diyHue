"""The Flask session key must be random per installation and persist on disk."""
import os
import stat


def _load(config_dir):
    from flaskUI.secret_key import load_or_create_secret_key
    return load_or_create_secret_key(config_dir)


def test_app_does_not_use_the_published_default_key(app_client):
    import HueEmulator3
    key = HueEmulator3.app.config["SECRET_KEY"]
    assert key != "change_this_to_be_secure"
    assert isinstance(key, str) and len(key) >= 64


def test_key_is_created_and_reused(app_client, tmp_path):
    first = _load(str(tmp_path))
    assert len(first) == 64
    assert _load(str(tmp_path)) == first


def test_key_file_is_readable_by_owner_only(app_client, tmp_path):
    _load(str(tmp_path))
    mode = stat.S_IMODE(os.stat(tmp_path / "flask_secret.key").st_mode)
    assert mode == 0o600


def test_two_installations_get_different_keys(app_client, tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    assert _load(str(tmp_path / "a")) != _load(str(tmp_path / "b"))


def test_empty_key_file_is_replaced(app_client, tmp_path):
    (tmp_path / "flask_secret.key").write_text("")
    assert len(_load(str(tmp_path))) == 64


def test_unwritable_directory_gives_a_temporary_key(app_client, tmp_path):
    key = _load(str(tmp_path / "missing"))
    assert len(key) == 64


def test_config_dir_that_is_not_a_path_gives_a_temporary_key(app_client):
    assert len(_load(None)) == 64
    assert _load(None) != _load(None)


def test_stored_key_is_stripped_of_whitespace(app_client, tmp_path):
    (tmp_path / "flask_secret.key").write_text("abc123\n")
    assert _load(str(tmp_path)) == "abc123"
