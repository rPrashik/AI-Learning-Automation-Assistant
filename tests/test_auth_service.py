from types import SimpleNamespace

import pytest
from dotenv import dotenv_values

import setup_admin
from services import auth_service as auth

USERNAME = "demo-admin"
PASSWORD = "synthetic test password"


@pytest.fixture
def configured(monkeypatch):
    digest, salt = auth.create_password_hash(PASSWORD)
    monkeypatch.setenv("ADMIN_USERNAME", USERNAME)
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", digest)
    monkeypatch.setenv("ADMIN_PASSWORD_SALT", salt)
    monkeypatch.setenv("ADMIN_LOCKOUT_SECONDS", "10")
    monkeypatch.setenv("ADMIN_SESSION_SECONDS", "20")
    return auth.AdminAuth()


def test_hash_and_success(configured):
    digest, salt = auth.create_password_hash(PASSWORD)
    assert bytes.fromhex(digest) == auth.password_digest(PASSWORD, bytes.fromhex(salt))
    assert auth.create_password_hash(PASSWORD)[1] != salt
    configured.require_session(configured.login(USERNAME, PASSWORD))


@pytest.mark.parametrize(("username", "password"), [
    ("other", PASSWORD), (USERNAME, "incorrect"),
])
def test_bad_credentials(configured, username, password):
    with pytest.raises(auth.AuthError) as error:
        configured.login(username, password)
    assert str(error.value) == auth.INVALID_LOGIN


@pytest.mark.parametrize(("field", "value"), [
    ("ADMIN_USERNAME", None), ("ADMIN_PASSWORD_HASH", "bad"),
    ("ADMIN_PASSWORD_SALT", "z" * 64),
])
def test_broken_configuration(configured, monkeypatch, field, value):
    if value is None:
        monkeypatch.delenv(field)
    else:
        monkeypatch.setenv(field, value)
    with pytest.raises(auth.AuthError):
        configured.login(USERNAME, PASSWORD)


def test_lockout_and_expiry(configured, monkeypatch):
    clock = [100.0]
    monkeypatch.setattr(auth, "monotonic", lambda: clock[0])
    for _ in range(5):
        with pytest.raises(auth.AuthError):
            configured.login("wrong", PASSWORD)
    with pytest.raises(auth.AuthError):
        configured.login(USERNAME, PASSWORD)
    clock[0] += 10
    token = configured.login(USERNAME, PASSWORD)
    configured.require_session(token)
    clock[0] += 20
    with pytest.raises(auth.AuthError):
        configured.require_session(token)


def test_logout_and_configuration_removal(configured, monkeypatch):
    token = configured.login(USERNAME, PASSWORD)
    configured.logout(token)
    with pytest.raises(auth.AuthError):
        configured.require_session(token)
    token = configured.login(USERNAME, PASSWORD)
    monkeypatch.delenv("ADMIN_PASSWORD_HASH")
    with pytest.raises(auth.AuthError):
        configured.require_session(token)


def test_setup_preserves_config_without_exposing_credentials(tmp_path, monkeypatch, capsys):
    path = tmp_path / ".env"
    path.write_text("GEMINI_MODEL=example-model\nLEADS_DB_PATH=demo.db\n")
    monkeypatch.setattr(setup_admin, "ENV_FILE", path)
    monkeypatch.setattr("builtins.input", lambda _: USERNAME)
    boundary_password = "Demo123!"
    monkeypatch.setattr(setup_admin, "getpass", lambda _: boundary_password)
    setup_admin.main()
    data = dotenv_values(path)
    assert data["GEMINI_MODEL"] == "example-model"
    assert data["LEADS_DB_PATH"] == "demo.db"
    assert boundary_password not in path.read_text()
    assert capsys.readouterr().out == "Administrator credentials saved.\n"
    assert data["ADMIN_PASSWORD_HASH"] == auth.password_digest(
        boundary_password, bytes.fromhex(data["ADMIN_PASSWORD_SALT"])
    ).hex()
    for name in ("ADMIN_USERNAME", "ADMIN_PASSWORD_HASH", "ADMIN_PASSWORD_SALT"):
        monkeypatch.setenv(name, data[name])
    verifier = auth.AdminAuth()
    verifier.require_session(verifier.login(USERNAME, boundary_password))


@pytest.mark.parametrize("password", ["Demo12!", "x" * 1025])
def test_password_length_rejects_out_of_bounds(password):
    with pytest.raises(ValueError, match="between 8 and 1,024"):
        auth.create_password_hash(password)


def test_password_length_accepts_maximum():
    digest, salt = auth.create_password_hash("x" * 1024)
    assert len(digest) == len(salt) == 64


def test_windows_password_masks_input_and_handles_backspace(monkeypatch, capsys):
    import sys

    keys = iter(("p", "x", "\b", "\xe0", "K", "w", "\r"))
    monkeypatch.setattr(setup_admin, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(sys.stderr, "isatty", lambda: True)
    monkeypatch.setitem(sys.modules, "msvcrt", SimpleNamespace(getwch=lambda: next(keys)))
    assert setup_admin.read_password("Password: ") == "pw"
    assert capsys.readouterr().err == "Password: **\b \b*\n"


def test_fallback_refuses_input_if_echo_cannot_be_disabled(monkeypatch):
    import warnings
    import sys

    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)

    def unsafe_getpass(_prompt):
        warnings.warn("Echo cannot be disabled.", setup_admin.GetPassWarning)

    monkeypatch.setattr(setup_admin, "getpass", unsafe_getpass)
    with pytest.raises(setup_admin.GetPassWarning):
        setup_admin.read_password("Password: ")
