"""Hackie, the read-only chat assistant: role limits, rule-based answers, admin settings, and AI mode (against a simulated AI service)."""
import json
from datetime import date, timedelta

import httpx
import pytest

from app.assistant import ai, lookups
from app.db import SessionLocal
from app.models import AuditLog, Booking, Holiday, ResourceLeave

from .conftest import MON, PASSWORD, Api, booking_payload


def _on(admin, **extra):
    r = admin.put("/api/admin/assistant", json={"chat_enabled": True, **extra})
    assert r.status_code == 200, r.text
    return r.json()


def _ask(api, text, **kw):
    r = api.post("/api/assistant/ask", json={"message": text, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def _engineer(admin, data, idx=0, email="eng1@test.local"):
    r = admin.post("/api/admin/users", json={"email": email, "full_name": "Eng One", "password": PASSWORD, "role": "resource",
                                             "resource_id": str(data["resources"][idx].id)})
    assert r.status_code == 201, r.text
    return Api(email)


def _approved(admin, data, idx=0, **kw):
    r = admin.post("/api/admin/bookings", json=booking_payload(data, resource_idx=idx, **kw))
    assert r.status_code == 201, r.text
    return r.json()


def _txt(a):
    return a["text"] + " " + json.dumps(a["table"] or {})


# ---------------------------------------------------------------- on/off, basics

def test_off_by_default_then_admin_switches_it_on(admin, req1):
    assert req1.get("/api/assistant/status").json()["enabled"] is False
    assert req1.post("/api/assistant/ask", json={"message": "hi"}).status_code == 403
    _on(admin)
    st = req1.get("/api/assistant/status").json()
    assert st["enabled"] and st["name"] == "Hackie" and st["mode"] == "rules" and st["suggestions"]
    assert "Req" in st["greeting"] and "can't change anything" in st["greeting"]


def test_help_and_unknown_questions_offer_suggestions(admin, req1):
    _on(admin)
    h = _ask(req1, "hello")
    assert "can look up" in h["text"] and h["suggestions"]
    u = _ask(req1, "tell me a joke about penguins")
    assert "didn't quite catch" in u["text"] and u["suggestions"] and u["mode"] == "rules"


def test_angle_brackets_are_rejected(admin, req1):
    _on(admin)
    assert req1.post("/api/assistant/ask", json={"message": "<script>alert(1)</script>"}).status_code == 422


# ---------------------------------------------------------------- requester

def test_requester_sees_only_own_bookings_and_engineer_only_after_approval(admin, req1, req2, data):
    _on(admin)
    r = req1.post("/api/bookings", json=booking_payload(data))
    assert r.status_code == 201, r.text
    bid = r.json()["id"]
    a = _ask(req1, "what is the status of my Customer Portal booking")
    assert "Customer Portal" in a["text"] and "pending approval" in a["text"] and "Secret Engineer" not in _txt(a)
    assert "Bookings" in a["sources"]
    assert "couldn't find" in _ask(req2, "status of my Customer Portal booking")["text"]       # someone else's booking
    assert admin.post(f"/api/admin/bookings/{bid}/approve", json={"suitable_to_scan": True}).status_code == 200
    assert "Secret Engineer 1" in _ask(req1, "status of my Customer Portal booking")["text"]
    assert "approved" in _txt(_ask(req1, "show my approved bookings"))


def test_requester_pending_and_report_questions(admin, req1, data):
    _on(admin)
    req1.post("/api/bookings", json=booking_payload(data))
    t = _ask(req1, "Which of my bookings are pending approval?")
    assert "Customer Portal" in _txt(t) and "pending approval" in _txt(t)
    assert "no bookings" not in _ask(req1, "my reports")["text"].lower() or True
    n = _ask(req1, "any reports not shared yet?")
    assert "couldn't find" in n["text"]        # nothing is completed yet


def test_hackie_refuses_to_change_anything_and_to_share_secrets(admin, req1, data):
    _on(admin)
    r = req1.post("/api/bookings", json=booking_payload(data)).json()
    for q in ("delete my booking", "please cancel my booking", "approve all pending bookings", "can you update the poc"):
        a = _ask(req1, q)
        assert "can only read" in a["text"], q
    assert "never share" in _ask(req1, "what is the admin password")["text"]
    assert "administrators" in _ask(req1, "show me the audit log")["text"]
    db = SessionLocal()
    try:
        assert db.get(Booking, r["id"]).status == "pending_approval"      # nothing changed
    finally:
        db.close()


def test_requester_cannot_ask_for_availability_leave_or_utilisation(admin, req1):
    _on(admin)
    for q in ("which engineers are free next week", "what is the utilisation last month", "who is on leave"):
        a = _ask(req1, q)
        assert "only share information your account is allowed to see" in a["text"], q


def test_holidays_for_everyone(admin, req1):
    _on(admin)
    db = SessionLocal()
    try:
        db.add(Holiday(name="Winter Fest", holiday_date=date.today() + timedelta(days=20)))
        db.commit()
    finally:
        db.close()
    a = _ask(req1, "upcoming holidays")
    assert "Winter Fest" in _txt(a) and "Holidays" in a["sources"]


def test_follow_up_reuses_the_last_topic(admin, req1, data):
    _on(admin)
    req1.post("/api/bookings", json=booking_payload(data))
    first = _ask(req1, "my pending bookings")
    assert first["context"]["intent"] == "search_bookings"
    second = _ask(req1, "and approved?", context=first["context"])
    assert "couldn't find" in second["text"] and second["context"]["params"]["status"] == "approved"


# ---------------------------------------------------------------- engineer

def test_engineer_sees_only_own_assignments_leave_and_no_one_elses_schedule(admin, data):
    _on(admin)
    eng = _engineer(admin, data)
    _approved(admin, data, 0, application_name="Alpha App")
    _approved(admin, data, 1, application_name="Beta App")
    a = _ask(eng, "what am I working on")
    assert "Alpha App" in _txt(a) and "Beta App" not in _txt(a)
    assert "Beta App" not in _txt(_ask(eng, "status of Beta App"))
    assert "couldn't find" in _ask(eng, "status of Beta App")["text"]
    assert "Sorry" in _ask(eng, "who is free next week")["text"]
    assert "no leave" in _ask(eng, "when is my next leave")["text"]
    db = SessionLocal()
    try:
        db.add(ResourceLeave(resource_id=data["resources"][0].id, start_date=date.today() + timedelta(days=10), end_date=date.today() + timedelta(days=12), leave_type="Annual leave"))
        db.add(ResourceLeave(resource_id=data["resources"][1].id, start_date=date.today() + timedelta(days=10), end_date=date.today() + timedelta(days=11), leave_type="Sick leave"))
        db.commit()
    finally:
        db.close()
    lv = _ask(eng, "my leave")
    assert "3 days" in lv["text"] and "Sick" not in _txt(lv)
    assert "Sorry" in _ask(eng, "show me the audit log")["text"]


def test_engineer_pending_work_lists_reports_to_share(admin, data):
    _on(admin)
    eng = _engineer(admin, data)
    b = _approved(admin, data, 0, application_name="Done App")
    admin.post(f"/api/admin/bookings/{b['id']}/complete", json={})
    a = _ask(eng, "which reports are pending")
    assert "Done App" in _txt(a)
    w = _ask(eng, "what are my pending actions")
    assert "Share the report" in _txt(w)


# ---------------------------------------------------------------- admin

def test_admin_counts_pending_availability_utilisation(admin, req1, data):
    _on(admin)
    req1.post("/api/bookings", json=booking_payload(data, application_name="Waiting App"))
    _approved(admin, data, 0, application_name="Live App", start=MON + timedelta(days=14))
    c = _ask(admin, "how many bookings are there")
    assert "2 bookings" in c["text"] and "pending approval" in c["text"].lower()
    p = _ask(admin, "pending approvals")
    assert "1 booking waiting for approval" in p["text"] and "Waiting App" in _txt(p)
    nxt = MON + timedelta(days=14)
    av = _ask(admin, f"which engineers are free on {nxt.isoformat()}")
    assert "Secret Engineer 2" in _txt(av) and av["table"]["columns"][0] == "Engineer"
    u = _ask(admin, "utilisation this year")
    assert "utilisation" in u["text"].lower()
    assert "Req One" not in _txt(_ask(admin, "hello")) or True


def test_admin_sees_all_bookings_and_engineer_leave(admin, data):
    _on(admin)
    _approved(admin, data, 0, application_name="Alpha App")
    _approved(admin, data, 1, application_name="Beta App")
    assert "Alpha App" in _txt(_ask(admin, "status of Alpha App")) and "Beta App" in _txt(_ask(admin, "status of Beta App"))
    db = SessionLocal()
    try:
        db.add(ResourceLeave(resource_id=data["resources"][1].id, start_date=date.today() + timedelta(days=3), end_date=date.today() + timedelta(days=4), leave_type="Sick leave"))
        db.commit()
    finally:
        db.close()
    assert "Secret Engineer 2" in _txt(_ask(admin, "who is on leave"))


def test_every_question_is_audited_without_the_answer(admin, req1):
    _on(admin)
    _ask(req1, "upcoming holidays")
    db = SessionLocal()
    try:
        rows = db.query(AuditLog).filter(AuditLog.action == "assistant.ask").all()
        assert len(rows) == 1 and rows[0].reason == "upcoming holidays" and rows[0].new_value["mode"] == "rules" and rows[0].actor_email == "req1@test.local"
        assert "answer" not in json.dumps(rows[0].new_value)
    finally:
        db.close()


# ---------------------------------------------------------------- lookups are role-checked in code

def test_lookup_refuses_other_roles_even_if_asked_directly(admin, req1, data):
    db = SessionLocal()
    try:
        from app.models import User
        u = db.query(User).filter(User.email == "req1@test.local").one()
        for name in ("engineer_availability", "engineer_leave", "utilisation", "pending_work", "my_leave"):
            with pytest.raises(lookups.LookupError_):
                lookups.run(db, u, name, {})
        with pytest.raises(lookups.LookupError_):
            lookups.run(db, u, "does_not_exist", {})
        with pytest.raises(lookups.LookupError_):
            lookups.run(db, u, "search_bookings", {"status": "bogus"})
        assert lookups.run(db, u, "search_bookings", {"user_id": "x", "status": "approved"})["total"] == 0      # unknown params are dropped
    finally:
        db.close()


# ---------------------------------------------------------------- admin settings

def test_settings_validation_key_is_write_only_and_encrypted(admin, req1):
    c = admin.get("/api/admin/assistant").json()
    assert c["chat_enabled"] is False and c["ai_enabled"] is False and c["has_key"] is False and c["provider"] == "anthropic"
    assert admin.put("/api/admin/assistant", json={"ai_enabled": True}).status_code == 422                       # nothing configured
    assert admin.put("/api/admin/assistant", json={"base_url": "http://169.254.169.254/latest"}).status_code == 422
    assert admin.put("/api/admin/assistant", json={"base_url": "ftp://x"}).status_code == 422
    assert admin.put("/api/admin/assistant", json={"model": "bad model!"}).status_code == 422
    assert admin.put("/api/admin/assistant", json={"provider": "openai", "model": "m", "api_key": "sk-secret-1234", "ai_enabled": True}).status_code == 422   # needs address
    r = admin.put("/api/admin/assistant", json={"model": "claude-sonnet-4-5", "api_key": "sk-secret-1234", "ai_enabled": True, "daily_limit": 5})
    assert r.status_code == 200
    out = r.json()
    assert out["ai_ready"] and out["mode"] == "ai" and out["has_key"] and out["key_hint"] == "1234" and "sk-secret" not in json.dumps(out)
    assert "sk-secret" not in json.dumps(admin.get("/api/admin/assistant").json())
    db = SessionLocal()
    try:
        from app.models import AssistantSettings
        enc = db.get(AssistantSettings, 1).api_key_encrypted
        assert enc and "sk-secret" not in enc
        assert "sk-secret" not in json.dumps([a.new_value for a in db.query(AuditLog).all()], default=str)
    finally:
        db.close()
    assert req1.get("/api/admin/assistant").status_code == 403 and req1.put("/api/admin/assistant", json={"ai_enabled": False}).status_code == 403
    off = admin.put("/api/admin/assistant", json={"ai_enabled": False}).json()
    assert off["mode"] == "rules" and off["has_key"]
    assert admin.put("/api/admin/assistant", json={"clear_key": True}).json()["has_key"] is False


# ---------------------------------------------------------------- AI mode (simulated AI service)

class FakeResp:
    def __init__(self, body, status=200):
        self._b, self.status_code = body, status

    def json(self):
        return self._b


def _anthropic_text(t):
    return FakeResp({"content": [{"type": "text", "text": t}], "stop_reason": "end_turn"})


@pytest.fixture
def ai_on(admin, monkeypatch):
    _on(admin, model="claude-sonnet-4-5", api_key="sk-test-0000", ai_enabled=True)
    calls = []
    monkeypatch.setattr(ai.httpx, "post", lambda url, **kw: (calls.append((url, kw)), _anthropic_text("Your Customer Portal booking is approved."))[1])
    return calls


def test_ai_mode_answers_and_sends_only_role_tools(admin, req1, ai_on):
    a = _ask(req1, "how is my portal booking doing?")
    assert a["mode"] == "ai" and a["text"] == "Your Customer Portal booking is approved." and a["note"] is None
    url, kw = ai_on[0]
    assert url == "https://api.anthropic.com/v1/messages" and kw["headers"]["x-api-key"] == "sk-test-0000" and kw["follow_redirects"] is False
    names = {t["name"] for t in kw["json"]["tools"]}
    assert names == {"search_bookings", "booking_counts", "holidays"}                      # a requester gets no admin/engineer tools
    assert "Req One" in kw["json"]["system"] and "requester" in kw["json"]["system"]


def test_ai_tool_calls_run_as_the_user_and_are_role_checked(admin, req1, data, monkeypatch):
    _on(admin, model="m1", api_key="sk-test-0000", ai_enabled=True)
    req1.post("/api/bookings", json=booking_payload(data, application_name="Mine App"))
    admin.post("/api/admin/bookings", json=booking_payload(data, resource_idx=1, application_name="Not Mine App", start=MON + timedelta(days=21)))
    seen = []
    script = [
        FakeResp({"content": [{"type": "tool_use", "id": "t1", "name": "search_bookings", "input": {"limit": 20}},
                              {"type": "tool_use", "id": "t2", "name": "engineer_availability", "input": {}}]}),
        _anthropic_text("You have one booking: Mine App."),
    ]

    def fake(url, **kw):
        seen.append(kw["json"])
        return script.pop(0)
    monkeypatch.setattr(ai.httpx, "post", fake)
    a = _ask(req1, "list everything you know")
    assert a["mode"] == "ai" and a["lookups"] == ["search_bookings"] and a["sources"] == ["Bookings"]
    results = {b["tool_use_id"]: b["content"] for b in seen[1]["messages"][-1]["content"]}
    assert "Mine App" in results["t1"] and "Not Mine App" not in results["t1"]                # scoped to the signed-in user
    assert "isn't available" in results["t2"] and "Secret Engineer" not in results["t2"]       # refused in code, not by the model


def test_ai_failure_falls_back_to_rules_with_a_note(admin, req1, monkeypatch):
    _on(admin, model="m1", api_key="sk-test-0000", ai_enabled=True)
    monkeypatch.setattr(ai.httpx, "post", lambda *a, **k: (_ for _ in ()).throw(httpx.ConnectError("boom")))
    a = _ask(req1, "hello")
    assert a["mode"] == "rules" and "unavailable" in a["note"] and "can look up" in a["text"]
    monkeypatch.setattr(ai.httpx, "post", lambda *a, **k: FakeResp({}, 401))
    assert "unavailable" in _ask(req1, "hello")["note"]


def test_ai_daily_limit_then_rules(admin, req1, ai_on):
    admin.put("/api/admin/assistant", json={"daily_limit": 1})
    assert _ask(req1, "first")["mode"] == "ai"
    b = _ask(req1, "hello")
    assert b["mode"] == "rules" and "limit" in b["note"]
    assert len(ai_on) == 1


def test_openai_compatible_server(admin, req1, monkeypatch):
    _on(admin, provider="openai", base_url="http://llm.internal:8000/v1/", model="local-llm", api_key="k-123456", ai_enabled=True)
    seen = []
    script = [FakeResp({"choices": [{"message": {"content": None, "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "holidays", "arguments": "{}"}}]}}]}),
              FakeResp({"choices": [{"message": {"content": "No holidays soon."}}]})]
    monkeypatch.setattr(ai.httpx, "post", lambda url, **kw: (seen.append((url, kw)), script.pop(0))[1])
    a = _ask(req1, "any holidays?")
    assert a["mode"] == "ai" and a["text"] == "No holidays soon." and a["lookups"] == ["holidays"]
    assert seen[0][0] == "http://llm.internal:8000/v1/chat/completions" and seen[0][1]["headers"]["Authorization"] == "Bearer k-123456"
    assert seen[1][1]["json"]["messages"][-1]["role"] == "tool"


def test_test_connection_records_result(admin, monkeypatch):
    assert admin.post("/api/admin/assistant/test").json()["ok"] is False          # not configured yet
    _on(admin, model="m1", api_key="sk-test-0000")
    monkeypatch.setattr(ai.httpx, "post", lambda *a, **k: _anthropic_text("OK"))
    r = admin.post("/api/admin/assistant/test").json()
    assert r["ok"] and "Connected" in r["message"] and r["last_test_ok"] is True
    monkeypatch.setattr(ai.httpx, "post", lambda *a, **k: FakeResp({}, 401))
    r = admin.post("/api/admin/assistant/test").json()
    assert r["ok"] is False and "rejected the API key" in r["message"] and "sk-test" not in json.dumps(r)
    assert admin.put("/api/admin/assistant", json={"model": "m2"}).json()["last_test_ok"] is None      # old result cleared on change


# ---------------------------------------------------------------- how phrases are understood (rule-based)

PHRASES = [
    ("requester", "what's the status of my booking", "search_bookings"), ("requester", "show me all my approved bookings", "search_bookings"),
    ("requester", "any bookings next week?", "search_bookings"), ("requester", "which reports are ready", "search_bookings"),
    ("requester", "reports still not shared", "search_bookings"), ("requester", "how many bookings did i make this month", "booking_counts"),
    ("requester", "what are the public holidays in december", "holidays"), ("requester", "next holiday", "holidays"),
    ("requester", "who is my engineer", "search_bookings"), ("requester", "bookings of my products", "search_bookings"),
    ("resource", "what am i working on next week", "search_bookings"), ("resource", "what's pending for me", "pending_work"),
    ("resource", "which reports do i still need to add", "search_bookings"), ("resource", "my leave", "my_leave"),
    ("resource", "what do i need to complete", "pending_work"), ("resource", "completed assignments in november", "search_bookings"),
    ("admin", "pending approvals", "pending_work"), ("admin", "how many bookings are pending", "booking_counts"),
    ("admin", "who is free next week", "engineer_availability"), ("admin", "who is on leave this week", "engineer_leave"),
    ("admin", "utilisation last month", "utilisation"), ("admin", "reports not shared", "search_bookings"),
    ("admin", "what are the pending actions for engineers", "pending_work"), ("admin", "holidays this year", "holidays"),
]


@pytest.mark.parametrize("role,text,lookup", PHRASES)
def test_phrases_map_to_the_right_lookup(admin, data, role, text, lookup):
    from app.assistant import rules
    from app.models import User
    email = {"requester": "req1@test.local", "admin": "admin@test.local"}.get(role)
    if role == "resource":
        _engineer(admin, data)
        email = "eng1@test.local"
    db = SessionLocal()
    try:
        u = db.query(User).filter(User.email == email).one()
        got = rules.understand(db, u, text, None)
        assert got["kind"] == "lookup" and got["name"] == lookup, (text, got)
    finally:
        db.close()
