"""Spark report feed: API key, every call is a new report unless it repeats the current one, history, emails."""
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db import SessionLocal
from app.main import app
from app.models import EmailNotificationLog

from .conftest import MON, booking_payload


@pytest.fixture()
def client(data):
    return TestClient(app)   # Spark: no browser session, only the API key


def _report_mails(bid):
    db = SessionLocal()
    try:
        return db.scalar(select(func.count()).select_from(EmailNotificationLog).where(
            EmailNotificationLog.booking_id == uuid.UUID(bid), EmailNotificationLog.template_key == "report_shared_poc"))
    finally:
        db.close()

URL1 = "https://contoso.sharepoint.com/sites/offsec/report-v1.pdf"
URL2 = "https://contoso.sharepoint.com/sites/offsec/report-met.pdf"


@pytest.fixture()
def key(admin):
    k = admin.post("/api/admin/integrations/spark/key").json()["api_key"]
    assert admin.put("/api/admin/integrations/spark", json={"enabled": True}).status_code == 200
    return k


def _approved(req1, admin, data):
    b = req1.post("/api/bookings", json=booking_payload(data, start=MON)).json()
    assert admin.post(f"/api/admin/bookings/{b['id']}/approve", json={"suitable_to_scan": True}).status_code == 200
    return b["id"]


def _send(client, key, bid, name="Not Met Report", url=URL1, **extra):
    return client.post("/api/integrations/spark/reports", headers={"X-API-Key": key} if key else {},
                       json={"booking_id": bid, "report_name": name, "report_url": url, **extra})


def test_feed_is_off_until_enabled(client, admin, req1, data):
    bid = _approved(req1, admin, data)
    k = admin.post("/api/admin/integrations/spark/key").json()["api_key"]
    r = _send(client, k, bid)
    assert r.status_code == 403 and r.json()["error"]["code"] == "integration_disabled"


def test_cannot_enable_without_key(admin):
    r = admin.put("/api/admin/integrations/spark", json={"enabled": True})
    assert r.status_code == 422 and r.json()["error"]["code"] == "no_api_key"


def test_bad_or_missing_key_is_401(client, admin, req1, data, key):
    bid = _approved(req1, admin, data)
    assert _send(client, None, bid).status_code == 401
    assert _send(client, "hk_spark_wrong", bid).status_code == 401
    assert req1.get(f"/api/bookings/{bid}").json()["report_shared"] is False


def test_report_saved_then_retry_ignored(client, admin, req1, data, key):
    bid = _approved(req1, admin, data)
    r = _send(client, key, bid, comments="first")
    assert r.status_code == 200 and r.json()["status"] == "saved" and r.json()["report"] == "Not Met Report"
    b = req1.get(f"/api/bookings/{bid}").json()
    assert b["report_shared"] and b["report_type"] == "V1" and b["report_url"] == URL1
    again = _send(client, key, bid)
    assert again.status_code == 200 and again.json()["status"] == "duplicate"
    assert len(req1.get(f"/api/bookings/{bid}").json()["reports"]) == 1


def test_later_reports_become_current_and_history_is_kept(client, admin, req1, data, key):
    bid = _approved(req1, admin, data)
    assert _send(client, key, bid, "not met report", URL1).json()["status"] == "saved"
    assert _send(client, key, bid, "Met Report", URL2).json()["status"] == "saved"
    b = req1.get(f"/api/bookings/{bid}").json()
    assert b["report_type"] == "Met" and b["report_url"] == URL2
    assert [(x["report_label"], x["is_current"], x["source"]) for x in b["reports"]] == [("Met Report", True, "spark"), ("Not Met Report", False, "spark")]
    # a new Not Met report after the Met one: latest wins again
    assert _send(client, key, bid, "Not Met Report", "https://contoso.sharepoint.com/sites/offsec/again.pdf").json()["status"] == "saved"
    assert req1.get(f"/api/bookings/{bid}").json()["report_type"] == "V1"


def test_validation_and_lookup_errors(client, admin, req1, data, key):
    bid = _approved(req1, admin, data)
    assert _send(client, key, bid, "Green Report").json()["error"]["code"] == "invalid_report_name"
    assert _send(client, key, bid, url="http://contoso.sharepoint.com/x.pdf").status_code == 422
    assert _send(client, key, bid, url="https://evil.example.com/x.pdf").json()["error"]["code"] == "report_url_not_allowed"
    assert _send(client, key, str(uuid.uuid4())).status_code == 404


def test_cancelled_booking_is_refused(client, admin, req1, data, key):
    bid = _approved(req1, admin, data)
    admin.post(f"/api/admin/bookings/{bid}/cancel", json={"reason": "No longer required"})
    assert _send(client, key, bid).status_code == 409


def test_email_for_each_new_report_not_for_repeats(client, admin, req1, data, key):
    bid = _approved(req1, admin, data)
    assert _report_mails(bid) == 0
    _send(client, key, bid)
    _send(client, key, bid)            # repeat: no second email
    assert _report_mails(bid) == 1
    _send(client, key, bid, "Met Report", URL2)
    assert _report_mails(bid) == 2


def test_manual_reports_join_the_same_history(admin, req1, data):
    bid = _approved(req1, admin, data)
    r = admin.put(f"/api/admin/bookings/{bid}/report", json={"report_shared": True, "report_type": "Met", "report_url": URL2, "notify_poc": False})
    assert r.status_code == 200, r.text
    reports = req1.get(f"/api/bookings/{bid}").json()["reports"]
    assert len(reports) == 1 and reports[0]["source"] == "manual" and reports[0]["is_current"]


def test_allow_lists_and_recent_calls(client, admin, req1, data, key):
    assert admin.put("/api/admin/integrations/spark", json={"allowed_ips": ["not-an-ip"]}).status_code == 422
    bid = _approved(req1, admin, data)
    assert admin.put("/api/admin/integrations/spark", json={"allowed_ips": ["203.0.113.0/24"]}).status_code == 200
    r = _send(client, key, bid)
    assert r.status_code == 403 and r.json()["error"]["code"] == "ip_not_allowed"
    cfg = admin.get("/api/admin/integrations/spark").json()
    assert cfg["recent_calls"][0]["result"] == "rejected" and "api_key" not in cfg and cfg["key_prefix"].startswith("hk_spark_")


def test_only_admins_manage_the_feed(req1):
    assert req1.get("/api/admin/integrations/spark").status_code == 403
    assert req1.post("/api/admin/integrations/spark/key").status_code == 403


def test_address_for_spark_can_be_internal(admin):
    assert admin.put("/api/admin/integrations/spark", json={"base_url": "http://hackeduler.internal:8080/"}).json()["endpoint"] == \
        "http://hackeduler.internal:8080/api/integrations/spark/reports"
    assert admin.put("/api/admin/integrations/spark", json={"base_url": "ftp://x"}).status_code == 422
    assert admin.put("/api/admin/integrations/spark", json={"base_url": ""}).json()["base_url"] is None
