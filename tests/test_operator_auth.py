from __future__ import annotations

import io
import sys

import pytest
from fastapi.testclient import TestClient

from app.commands import cli
from app.operator_ui import app as operator_app
from app.operator_ui.auth import SESSION_COOKIE, hash_password, verify_password

ADMIN_EMAIL = "adesh@thebesads.com"
ADMIN_PASSWORD = "right-password"
ADMIN_HASH = hash_password(ADMIN_PASSWORD, salt=b"test-salt-123456")
SESSION_SECRET = "test-session-secret-" + ("x" * 48)


def test_anonymous_request_redirects_to_login(client):
    response = client.get("/", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/login?next=%2F"


def test_correct_credentials_create_secure_session(client):
    response = client.post(
        "/login",
        data={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD, "next": "/"},
        follow_redirects=False,
    )

    assert response.status_code == 303
    assert response.headers["location"] == "/"
    cookie = response.headers["set-cookie"]
    assert SESSION_COOKIE in cookie
    assert "HttpOnly" in cookie
    assert "Secure" in cookie
    assert "samesite=lax" in cookie.lower()
    assert ADMIN_PASSWORD not in cookie
    assert ADMIN_HASH not in cookie


def test_wrong_password_is_rejected_without_field_hint(client):
    response = client.post(
        "/login",
        data={"email": ADMIN_EMAIL, "password": "wrong-password", "next": "/"},
    )

    body = response.text
    assert response.status_code == 401
    assert "Invalid email or password" in body
    assert "wrong-password" not in body
    assert ADMIN_PASSWORD not in body
    assert ADMIN_HASH not in body
    assert "incorrect password" not in body.lower()
    assert "unknown email" not in body.lower()


def test_logout_destroys_session(client):
    client.post("/login", data={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD, "next": "/"})

    logout = client.get("/logout", follow_redirects=False)
    redirected = client.get("/", follow_redirects=False)

    assert logout.status_code == 303
    assert logout.headers["location"] == "/login"
    assert SESSION_COOKIE in logout.headers["set-cookie"]
    assert redirected.status_code == 303
    assert redirected.headers["location"].startswith("/login")


def test_authenticated_user_can_access_dashboard(client):
    client.post("/login", data={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD, "next": "/"})

    response = client.get("/")

    assert response.status_code == 200
    assert "Ready for the next advertiser scan" in response.text
    assert ADMIN_EMAIL in response.text


def test_static_files_and_health_are_public(client):
    health = client.get("/health")
    static = client.get("/static/app.css")

    assert health.status_code == 200
    assert health.json() == {"ok": True}
    assert static.status_code == 200
    assert "Operator authentication" in static.text


def test_login_page_does_not_render_password_or_hash(client):
    response = client.get("/login")

    assert response.status_code == 200
    assert ADMIN_PASSWORD not in response.text
    assert ADMIN_HASH not in response.text


def test_health_endpoint_is_registered():
    source = (operator_app.ROOT / "app.py").read_text()

    assert '@app.get("/health")' in source


def test_hash_password_command_reads_stdin_without_echoing_plaintext(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["main.py", "hash-password", "--password-stdin"])
    monkeypatch.setattr(sys, "stdin", io.StringIO(ADMIN_PASSWORD))

    cli.main()

    output = capsys.readouterr().out.strip()
    assert ADMIN_PASSWORD not in output
    assert verify_password(ADMIN_PASSWORD, output)


def _dashboard_payload():
    return (
        {
            "advertisers": 0,
            "scans": 0,
            "creatives": 0,
            "landings": 0,
            "assets": 0,
            "stories": 0,
            "topics": 0,
            "campaigns": 0,
        },
        [],
        [],
    )


def _configure_auth(monkeypatch):
    monkeypatch.setenv("ADINTEL_ADMIN_EMAIL", ADMIN_EMAIL)
    monkeypatch.setenv("ADINTEL_ADMIN_PASSWORD_HASH", ADMIN_HASH)
    monkeypatch.setenv("ADINTEL_SESSION_SECRET", SESSION_SECRET)


@pytest.fixture
def client(monkeypatch):
    _configure_auth(monkeypatch)
    monkeypatch.setattr(operator_app, "migrate", lambda: None)
    monkeypatch.setattr(operator_app.queries, "dashboard", _dashboard_payload)
    with TestClient(operator_app.app, base_url="https://testserver") as test_client:
        yield test_client
