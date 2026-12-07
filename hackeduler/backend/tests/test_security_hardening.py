"""Host-header allow-list, HSTS and '<' / '>' in comment fields."""
import pytest
from fastapi.testclient import TestClient

from app.main import app

from .conftest import MON, booking_payload


@pytest.fixture()
def client(data):
    return TestClient(app)


def test_unknown_host_rejected(client):
    r = client.get("/api/health", headers={"Host": "evil.example.com"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "invalid_host"
    assert client.get("/api/health", headers={"Host": "localhost:8080"}).status_code == 200
    assert client.get("/api/health").status_code == 200


def test_forwarded_host_is_ignored(client):
    r = client.get("/api/health", headers={"X-Forwarded-Host": "evil.example.com"})
    assert r.status_code == 200 and "evil" not in r.text


def test_allowed_hosts_setting(client, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "allowed_hosts", "10.1.2.3, hackeduler.example.com")
    assert client.get("/api/health", headers={"Host": "10.1.2.3:7071"}).status_code == 200
    assert client.get("/api/health", headers={"Host": "HACKEDULER.example.com"}).status_code == 200
    assert client.get("/api/health", headers={"Host": "other.example.com"}).status_code == 400
    monkeypatch.setattr(get_settings(), "allowed_hosts", "*")
    assert client.get("/api/health", headers={"Host": "anything.example.com"}).status_code == 200


def test_hsts_over_https(client):
    assert "strict-transport-security" not in client.get("/api/health").headers
    r = client.get("/api/health", headers={"X-Forwarded-Proto": "https"})
    assert r.headers["strict-transport-security"] == "max-age=31536000; includeSubDomains"


def test_angle_brackets_rejected_in_comments(req1, data):
    p = booking_payload(data, start=MON)
    for bad in ("<script>alert(1)</script>", "a > b", "x < y"):
        r = req1.post("/api/bookings", json={**p, "additional_comments": bad})
        assert r.status_code == 422 and "cannot contain" in r.json()["error"]["message"]
    ok = req1.post("/api/bookings", json={**p, "additional_comments": "Retest passed (3 Dec) - all good & fixed"})
    assert ok.status_code in (200, 201)


def test_angle_brackets_rejected_in_other_fields_but_not_passwords(req1, admin, data):
    assert req1.post("/api/bookings", json={**booking_payload(data, start=MON), "application_name": "App <x>"}).status_code == 422
    r = req1.post("/api/auth/login", json={"email": "a@b.co", "password": "Pa<ss>word-12345"})
    assert r.status_code != 422


def test_angle_brackets_rejected_in_reasons(req1, admin, data):
    b = req1.post("/api/bookings", json=booking_payload(data, start=MON)).json()
    r = admin.post(f"/api/admin/bookings/{b['id']}/reject", json={"reason": "no <b>slot</b>"})
    assert r.status_code == 422


def test_web_csp_has_no_unsafe_keywords():
    """The web container's CSP must stay free of unsafe-inline / unsafe-eval, data: URLs and wildcards."""
    import re
    from pathlib import Path
    conf = (Path(__file__).resolve().parents[2] / "frontend" / "security-headers.conf").read_text()
    csp = re.search(r'add_header Content-Security-Policy "([^"]+)"', conf).group(1)
    assert "unsafe-" not in csp and "data:" not in csp and "*" not in csp
    directives = dict(d.strip().split(" ", 1) for d in csp.split(";") if d.strip())
    assert directives["script-src"] == "'self'" and directives["style-src"] == "'self'"
    assert "style-src-attr" not in directives and directives["frame-ancestors"] == "'none'"
