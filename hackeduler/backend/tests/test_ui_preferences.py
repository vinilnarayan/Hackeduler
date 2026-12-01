"""Personal look of the app: style A/B and light/dark/system, saved per user, with an organisation default."""
from fastapi.testclient import TestClient


def test_new_user_has_no_choice_and_sees_the_org_default(req1):
    me = req1.get("/api/auth/me").json()
    assert me["user"]["ui_style"] is None and me["user"]["ui_mode"] is None
    assert me["ui_defaults"] == {"style": "A", "mode": "system"}


def test_public_ui_defaults_endpoint_needs_no_sign_in(data):
    from app.main import app
    r = TestClient(app).get("/api/auth/ui-defaults")
    assert r.status_code == 200 and r.json() == {"style": "A", "mode": "system"}


def test_user_saves_and_clears_own_choice(req1, req2):
    r = req1.patch("/api/auth/preferences", json={"ui_style": "B", "ui_mode": "dark"})
    assert r.status_code == 200 and r.json()["user"]["ui_style"] == "B" and r.json()["user"]["ui_mode"] == "dark"
    assert req1.get("/api/auth/me").json()["user"]["ui_mode"] == "dark"
    assert req2.get("/api/auth/me").json()["user"]["ui_style"] is None               # nobody else is affected
    only_mode = req1.patch("/api/auth/preferences", json={"ui_mode": "light"}).json()["user"]
    assert only_mode["ui_style"] == "B" and only_mode["ui_mode"] == "light"          # an omitted field is left alone
    cleared = req1.patch("/api/auth/preferences", json={"ui_style": None, "ui_mode": None}).json()["user"]
    assert cleared["ui_style"] is None and cleared["ui_mode"] is None


def test_invalid_values_are_rejected(req1):
    assert req1.patch("/api/auth/preferences", json={"ui_style": "C"}).status_code == 422
    assert req1.patch("/api/auth/preferences", json={"ui_mode": "sepia"}).status_code == 422
    assert req1.patch("/api/auth/preferences", json={"role": "admin"}).status_code == 422


def test_admin_sets_the_organisation_default(admin, req1):
    assert admin.put("/api/admin/settings", json={"values": {"ui_default_style": "B", "ui_default_mode": "dark"}}).status_code == 200
    assert req1.get("/api/auth/me").json()["ui_defaults"] == {"style": "B", "mode": "dark"}
    assert admin.put("/api/admin/settings", json={"values": {"ui_default_style": "Z"}}).status_code == 422
    assert admin.put("/api/admin/settings", json={"values": {"ui_default_mode": "sepia"}}).status_code == 422


def test_preferences_cannot_change_while_acting_as_someone(admin, req1):
    uid = req1.get("/api/auth/me").json()["user"]["id"]
    assert admin.post(f"/api/auth/act-as/{uid}").status_code == 200
    assert admin.patch("/api/auth/preferences", json={"ui_mode": "dark"}).status_code == 403
    admin.post("/api/auth/act-as/exit")


def test_preferences_require_sign_in(data):
    from app.main import app
    assert TestClient(app).patch("/api/auth/preferences", json={"ui_mode": "dark"}).status_code in (401, 403)
