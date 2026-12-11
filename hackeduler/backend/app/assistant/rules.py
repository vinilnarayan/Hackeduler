"""Rule-based Hackie: understands a question from keywords, picks one read-only lookup and writes the answer from a template.
No AI, nothing leaves the server. Used when the AI model is switched off (or unavailable)."""
from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Booking, BookingStatus, User
from . import lookups
from .lookups import LookupError_, role_of

MONTHS = {m: i + 1 for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"])}
MONTHS.update({k[:3]: v for k, v in list(MONTHS.items())}); MONTHS["sept"] = 9

SUGGESTIONS = {
    "requester": ["My pending bookings", "Which reports are ready?", "Upcoming holidays", "My bookings this month"],
    "resource": ["What am I working on next week?", "Which reports are pending?", "My leave", "Upcoming holidays"],
    "admin": ["Pending approvals", "Engineers free next week", "Reports not shared", "Utilisation last month"],
}
HELP = {
    "requester": "I can look up your bookings (status, dates, engineer, POC, days), your reports, bookings of your products, and public holidays. I can't change anything.",
    "resource": "I can look up your assignments (next week, this month, by application), reports still to add, bookings to mark completed, your leave and public holidays. I can't change anything.",
    "admin": "I can look up bookings and counts, pending approvals and pending work, reports not shared, engineers' availability and leave, utilisation, and holidays. I can't change anything.",
}


# ---------------------------------------------------------------- dates

def _week(d: date) -> tuple[date, date]:
    a = d - timedelta(days=d.weekday())
    return a, a + timedelta(days=6)


def _month_range(y: int, m: int) -> tuple[date, date]:
    a = date(y, m, 1)
    b = (date(y + (m == 12), m % 12 + 1, 1)) - timedelta(days=1)
    return a, b


def parse_dates(text: str, today: date, future: bool = False) -> tuple[date, date, str] | None:
    t = text.lower()
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", t)
    if m:
        try:
            d = date(int(m[1]), int(m[2]), int(m[3])); return d, d, d.isoformat()
        except ValueError:
            pass
    m = re.search(r"\bnext (\d{1,3}) (day|week|month)s?\b", t)
    if m:
        n = int(m[1]) * {"day": 1, "week": 7, "month": 30}[m[2]]
        return today, today + timedelta(days=n), f"the next {m[1]} {m[2]}s"
    if "today" in t: return today, today, "today"
    if "tomorrow" in t: return today + timedelta(days=1), today + timedelta(days=1), "tomorrow"
    if "yesterday" in t: return today - timedelta(days=1), today - timedelta(days=1), "yesterday"
    if "this week" in t: return (*_week(today), "this week")
    if "next week" in t: return (*_week(today + timedelta(days=7)), "next week")
    if "last week" in t: return (*_week(today - timedelta(days=7)), "last week")
    if "this month" in t: return (*_month_range(today.year, today.month), "this month")
    if "next month" in t:
        y, mo = (today.year + (today.month == 12), today.month % 12 + 1); return (*_month_range(y, mo), "next month")
    if "last month" in t or "previous month" in t:
        y, mo = (today.year - (today.month == 1), (today.month - 2) % 12 + 1); return (*_month_range(y, mo), "last month")
    if "this year" in t: return date(today.year, 1, 1), date(today.year, 12, 31), "this year"
    m = re.search(r"\b(?:(\d{1,2})(?:st|nd|rd|th)? )?(january|february|march|april|may|june|july|august|september|sept|october|november|december|jan|feb|mar|apr|jun|jul|aug|sep|oct|nov|dec)(?: (\d{1,2})(?:st|nd|rd|th)?)?(?:,? (\d{4}))?\b", t)
    if m and (m[2] not in ("may", "mar") or re.search(r"\b(in|of|for|during|on|next|this)\s+" + m[2] + r"\b|\b\d{1,2}\s+" + m[2] + r"\b|\b" + m[2] + r"\s+\d", t)):
        mo = MONTHS[m[2]]; day = m[1] or m[3]
        y = int(m[4]) if m[4] else today.year
        if not m[4] and future and (mo < today.month or (day and mo == today.month and int(day) < today.day)):
            y += 1
        if day:
            try:
                d = date(y, mo, int(day)); return d, d, d.strftime("%d %b %Y")
            except ValueError:
                return None
        return (*_month_range(y, mo), date(y, mo, 1).strftime("%B %Y"))
    if re.search(r"\b(upcoming|coming|future)\b", t):
        return today, today + timedelta(days=90), "the next 90 days"
    return None


# ---------------------------------------------------------------- understanding

STATUS_PATTERNS = [
    (r"\b(rejected|declined)\b", BookingStatus.REJECTED), (r"\b(cancelled|canceled)\b", BookingStatus.CANCELLED),
    (r"\bexpired\b", BookingStatus.EXPIRED), (r"\b(completed|complete|done|finished|closed)\b", BookingStatus.COMPLETED),
    (r"\bapproved\b", BookingStatus.APPROVED), (r"\b(pending|awaiting|waiting for approval)\b", BookingStatus.PENDING),
]
WRITE = re.compile(r"^(?:please |kindly |can you |could you |would you |i want to |i would like to |i need to |help me |let'?s )*"
                   r"(delete|remove|approve|reject|create|add|update|edit|modify|reschedule|submit|mark|assign|set|send|cancel (?:my|the|this|that|booking|it)|book (?:me|a|an|the|for)|change|restore|complete (?:my|the|this|that|booking|it))\b")
SECRET = re.compile(r"\b(password|passwords|api key|secret|token|credential|credentials|encryption key|private key)\b")
ADMIN_ONLY = re.compile(r"\b(audit log|audit trail|all users|user list|users list|list of users|sso|single sign|smtp|email log|integration settings|admin settings)\b")


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s\-:/']", " ", s.lower())).strip()


def _app_names(db: Session, user: User, p: dict) -> list[str]:
    try:
        where = lookups._scope(db, user, p)
        rows = db.execute(select(Booking.application_name).where(*where).distinct().limit(400)).all()
    except Exception:                                  # noqa: BLE001 - never let name matching break an answer
        return []
    return sorted({r[0] for r in rows if r[0]}, key=len, reverse=True)


GUESS = [re.compile(r"\bstatus of (?:my |the |our )?(.+)$"), re.compile(r"\b(?:bookings?|assignments?|reports?|engineers?) (?:for|of|on) (?:my |the |our )?(.+)$"),
         re.compile(r"\babout (?:my |the |our )?(.+)$")]
NOT_NAMES = {"me", "my", "us", "it", "all", "this", "that", "these", "those", "today", "tomorrow", "yesterday", "week", "month", "year", "next", "last", "mine", "everything",
             "bookings", "booking", "reports", "report", "assignments", "pending", "completed", "approved", "now", "the", "a", "an", "any"}


def _guess_name(t: str, today: date) -> str | None:
    """An application name the person typed that is not among the bookings they can see ('status of Beta App'): look for it anyway,
    so the answer is 'nothing found' instead of an unrelated list."""
    for rx in GUESS:
        m = rx.search(t)
        if not m:
            continue
        cand = re.sub(r"\s+(booking|bookings|application|app|project|assignment|report|status|please|now|today)$", "", m[1].strip()).strip(" ?.")
        words = cand.split()
        if not cand or len(cand) < 2 or len(words) > 5 or all(w in NOT_NAMES for w in words) or parse_dates(cand, today) or re.search(r"\b(next|last|this|pending|approved|completed|rejected|cancelled|expired)\b", cand):
            continue
        return cand
    return None


def understand(db: Session, user: User, text: str, context: dict | None) -> dict:
    """-> {"kind": "lookup", "name", "params", "label"} | {"kind": "say", "text"} | {"kind": "unknown"}"""
    role, today = role_of(user), lookups._today(db)
    t = _norm(text)
    if not t:
        return {"kind": "unknown"}
    if re.match(r"^(hi|hello|hey|hola|good (morning|afternoon|evening)|help|what can you do|how can you help|who are you)\b", t) or t in ("?", "menu"):
        return {"kind": "say", "text": HELP[role], "help": True}
    if SECRET.search(t):
        return {"kind": "say", "text": "I never share passwords, keys or other credentials, and I can't see them."}
    if WRITE.search(t):
        return {"kind": "say", "text": "I can only read data, so I can't create, change, approve or delete anything. Please use the matching screen for that" +
                (". I can summarise the booking for you if that helps." if role != "resource" else ". I can show you the details first if that helps.")}
    if ADMIN_ONLY.search(t) and role != "admin":
        return {"kind": "say", "text": "Sorry, I can only share information your account is allowed to see. That is for administrators. I can show your own bookings instead."}

    params: dict[str, Any] = {}
    label = ""
    fut = bool(re.search(r"\b(holiday|leave|free|available|next|upcoming)\b", t))
    dr = parse_dates(t, today, future=fut)
    if dr:
        params["date_from"], params["date_to"], label = dr[0].isoformat(), dr[1].isoformat(), dr[2]
    for rx, st in STATUS_PATTERNS:
        if re.search(rx, t):
            params["status"] = st
            break
    q = re.search(r'"([^"]{2,60})"', text)
    if q:
        params["text"] = q[1]
    else:
        for name in _app_names(db, user, params):
            if name.lower() in t:
                params["text"] = name
                break
    if "text" not in params and re.search(r"\b(status|booking|bookings|assignment|assignments|report|reports|engineer|poc)\b", t):
        g = _guess_name(t, today)
        if g:
            params["text"] = g
    if role == "requester" and re.search(r"\b(my product|our product|team'?s? bookings|colleagues?)\b", t):
        params["scope"] = "product"

    def lk(name: str, **extra) -> dict:
        return {"kind": "lookup", "name": name, "params": {**{k: v for k, v in params.items() if k in lookups.LOOKUPS[name].params}, **extra}, "label": label}

    if re.search(r"\bholidays?\b|\bfestival\b|\bbank holiday\b", t):
        return lk("holidays")
    if re.search(r"\butili[sz]ation\b|\bcapacity\b|\bplanned vs actual\b|\bworkload\b|\bhow busy\b", t):
        return lk("utilisation") if role == "admin" else {"kind": "say", "text": "Sorry, I can only share information your account is allowed to see. Utilisation figures are for administrators."}
    if re.search(r"\b(leave|vacation|time off|holiday plans?|away)\b", t):
        if role == "resource" and not re.search(r"\b(team|everyone|others|other engineers|who)\b", t):
            return lk("my_leave")
        if role == "admin":
            return lk("engineer_leave")
        return {"kind": "say", "text": "Sorry, I can only share information your account is allowed to see. Leave is recorded for engineers and visible to administrators."}
    if re.search(r"\bpending (actions?|work|tasks?|items?)\b|\bto do\b|\btodo\b|\bneed(s)? (to be )?(completed|closed|my attention|action)\b|\bwaiting (for|on) me\b|\bwhat s pending\b|\bwhat is pending\b|\bpending for me\b|\bwhat should i do\b|\boutstanding\b|\bto (close|complete)\b", t):
        if role in ("resource", "admin"):
            return lk("pending_work")
    if role == "admin" and re.search(r"\bpending approvals?\b|\bawaiting approval\b|\bneed approval\b|\bwaiting for approval\b", t):
        return lk("pending_work")
    has_report = "report" in t
    if re.search(r"\b(free|available|availability|bench|unbooked|idle|who can)\b", t) and not has_report:
        if role == "admin":
            return lk("engineer_availability")
        return {"kind": "say", "text": "Sorry, I can only share information your account is allowed to see. Other engineers' schedules are not available to your account. You can check the calendar when you make a booking."}
    if re.search(r"\bhow many\b|\bcount\b|\bnumber of\b|\btotal\b", t):
        params.pop("status", None) if not re.search(r"\b(approved|completed|rejected|cancelled|canceled|expired|pending)\b", t) else None
        return lk("booking_counts")
    if has_report:
        if re.search(r"\b(not shared|not ready|pending|waiting|missing|still|yet|outstanding|not available|to share|to add)\b", t):
            params.pop("status", None)
            return lk("search_bookings", report="not_shared")
        if re.search(r"\b(shared|ready|received|available|done|submitted)\b", t) and "text" not in params:
            params.pop("status", None)
            return lk("search_bookings", report="shared")
        return lk("search_bookings")
    if re.search(r"\b(booking|bookings|assignment|assignments|status|schedule|working on|project|engineer|resource|poc|activity|assessment|test|pentest)\b", t) \
            or "status" in params or "text" in params or dr:
        return lk("search_bookings")
    # follow-up: "and next week?", "what about completed?"
    if context and context.get("intent") in lookups.LOOKUPS and (params or len(t.split()) <= 6):
        name = context["intent"]
        merged = {**(context.get("params") or {}), **params}
        if lookups.role_of(user) in lookups.LOOKUPS[name].roles:
            return {"kind": "lookup", "name": name, "params": {k: v for k, v in merged.items() if k in lookups.LOOKUPS[name].params}, "label": label}
    return {"kind": "unknown"}


# ---------------------------------------------------------------- answers

def _d(s: str | None) -> str:
    if not s:
        return "-"
    d = date.fromisoformat(s)
    return d.strftime("%d %b").lstrip("0")


def _span(a: str | None, b: str | None) -> str:
    if not a:
        return "not scheduled"
    return _d(a) if a == b or not b else f"{_d(a)} – {_d(b)}"


def _days(bk: dict) -> str:
    if bk.get("days_planned") is None:
        return "-"
    return f"{bk['days_planned']} planned" + (f", {bk['days_utilised']} utilised" if bk.get("days_utilised") is not None else "")


def _report(bk: dict) -> str:
    r = bk["report"]
    if r["shared"]:
        return (r["type"] or "Shared") + (f" ({_d(r['shared_on'])})" if r.get("shared_on") else "")
    return "Not shared" if bk["status"] == BookingStatus.COMPLETED else "-"


def _plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


def _filters_text(f: dict, label: str) -> str:
    bits = []
    if f.get("status"):
        bits.append(BookingStatus.LABELS[f["status"]].lower())
    if f.get("text"):
        bits.append(f"matching “{f['text']}”")
    if f.get("report") == "not_shared":
        bits.append("with no report shared yet")
    if f.get("report") == "shared":
        bits.append("with a shared report")
    if label:
        bits.append(label if label.startswith(("today", "tomorrow", "yesterday")) else f"in {label}" if label[0].isalpha() and label.split()[0] in [m.title() for m in MONTHS] else label)
    return " ".join(bits)


def render(name: str, data: dict, user: User, label: str) -> dict:
    role = role_of(user)
    ans: dict[str, Any] = {"text": "", "table": None}
    if name == "search_bookings":
        bks, total, f = data["bookings"], data["total"], data["filters"]
        ft = _filters_text(f, label)
        if not bks:
            ans["text"] = "I couldn't find any bookings" + (f" ({ft})" if ft else "") + " that you can see."
            return ans
        who = "There are" if role == "admin" else "You have"
        if len(bks) == 1:
            b = bks[0]
            lines = [f"{b['application']} v{b['version']} ({b['activity']}) is {b['status_label'].lower()}."]
            lines.append(f"Dates: {_span(b['start_date'], b['end_date'])}" + (f" ({_days(b)})" if b['days_planned'] is not None else "") + ".")
            if b["engineers"]:
                lines.append("Engineer: " + ", ".join(b["engineers"]) + ".")
            if b["status"] in (BookingStatus.APPROVED, BookingStatus.COMPLETED) or b["report"]["shared"]:
                r = b["report"]
                lines.append(("Report: " + (r["type"] or "shared") + (f", shared {_d(r['shared_on'])}" if r.get("shared_on") else "") + (f". Comment: {r['comments']}" if r.get("comments") else "") + ".") if r["shared"]
                             else "Report: not shared yet.")
            if b.get("rejection_reason"):
                lines.append("Rejected because: " + b["rejection_reason"])
            if b.get("cancellation_reason"):
                lines.append("Cancelled because: " + b["cancellation_reason"])
            if b.get("comment"):
                lines.append("Comment: " + b["comment"])
            ans["text"] = " ".join(lines)
            return ans
        ans["text"] = f"{who} {_plural(total, 'booking')}" + (f" {ft}" if ft else "") + (f" (showing the first {len(bks)})" if total > len(bks) else "") + ":"
        cols = ["Application", "Activity", "Status", "Dates", "Days"]
        cols += ["POC"] if role == "resource" else ["Engineer"]
        cols += ["Report"]
        ans["table"] = {"columns": cols, "rows": [
            [f"{b['application']} v{b['version']}", b["activity"], b["status_label"], _span(b["start_date"], b["end_date"]), _days(b),
             (b["poc_name"] if role == "resource" else (", ".join(b["engineers"]) or "-")), _report(b)] for b in bks]}
    elif name == "booking_counts":
        c = data["by_status"]
        shown = [(BookingStatus.LABELS[s], n) for s, n in c.items() if n]
        ans["text"] = (f"{'There are' if role == 'admin' else 'You have'} {_plural(data['total'], 'booking')}" + (f" {label}" if label else "") +
                       (": " + ", ".join(f"{n} {l.lower()}" for l, n in shown) + "." if shown else "."))
        if role == "admin" and data.get("pending_by_product"):
            ans["text"] += " Pending approvals by product: " + ", ".join(f"{k} {v}" for k, v in data["pending_by_product"].items()) + "."
        ans["table"] = {"columns": ["Status", "Bookings"], "rows": [[l, n] for l, n in shown]} if shown else None
    elif name == "pending_work":
        tc, tr = data["to_mark_completed"], data["reports_to_share"]
        rows = [[f"{b['application']} v{b['version']}", "Mark as completed", f"ended {_d(b['end_date'])}"] for b in tc] + \
               [[f"{b['application']} v{b['version']}", "Share the report", f"completed {_d(b['completed_on'] or b['end_date'])}"] for b in tr]
        if role == "admin":
            rows = [[f"{b['application']} v{b['version']}", "Approve or reject", f"submitted {_d(b['submitted'])}"] for b in data["pending_approval"]] + rows
            head = f"{_plural(data['pending_approval_total'], 'booking')} waiting for approval, {_plural(len(tc), 'booking')} to mark completed and {_plural(len(tr), 'report')} to share"
            if data["open_conflicts"]:
                head += f", and {_plural(data['open_conflicts'], 'open conflict')}"
            ans["text"] = head + "."
        else:
            ans["text"] = (f"You have {_plural(len(tc), 'booking')} to mark completed and {_plural(len(tr), 'report')} to share." if rows else "You're all caught up: nothing is waiting for you.")
        ans["table"] = {"columns": ["Booking", "To do", "When"], "rows": rows} if rows else None
    elif name == "holidays":
        hs = data["holidays"]
        if not hs:
            ans["text"] = f"There are no public holidays between {_d(data['from'])} and {_d(data['to'])}."
            return ans
        ans["text"] = f"The next public holiday is {hs[0]['name']} on {hs[0]['weekday']} {_d(hs[0]['date'])}." if len(hs) == 1 else f"{_plural(len(hs), 'public holiday')} between {_d(data['from'])} and {_d(data['to'])}:"
        ans["table"] = {"columns": ["Date", "Day", "Holiday"], "rows": [[_d(h["date"]), h["weekday"], h["name"]] for h in hs]} if len(hs) > 1 else None
    elif name in ("my_leave", "engineer_leave"):
        lv = data["leave"]
        if not lv:
            ans["text"] = ("You have no leave" if name == "my_leave" else "No engineer is on leave") + f" between {_d(data['from'])} and {_d(data['to'])}."
            return ans
        ans["text"] = (f"Your next leave is {_span(lv[0]['from'], lv[0]['to'])} ({_plural(lv[0]['days'], 'day')})." if name == "my_leave" and len(lv) == 1
                       else f"{_plural(len(lv), 'leave entry', 'leave entries')} between {_d(data['from'])} and {_d(data['to'])}:")
        if len(lv) > 1 or name == "engineer_leave":
            cols = (["Engineer"] if name == "engineer_leave" else []) + ["From", "To", "Type", "Days"]
            ans["table"] = {"columns": cols, "rows": [([l["engineer"]] if name == "engineer_leave" else []) + [_d(l["from"]), _d(l["to"]), l["type"], l["days"]] for l in lv]}
    elif name == "engineer_availability":
        eng = data["engineers"]
        free = [e["engineer"] for e in eng if e["free_days"] == data["working_days"] and data["working_days"]]
        ans["text"] = (f"{_span(data['from'], data['to'])} has {_plural(data['working_days'], 'working day')}. " +
                       (("Free for all of it: " + ", ".join(free) + ". ") if free else "Nobody is free for all of it. ") +
                       "Details per engineer:")
        ans["table"] = {"columns": ["Engineer", "Free days", "Booked", "On leave"], "rows": [[e["engineer"], e["free_days"], e["booked_days"], e["leave_days"]] for e in eng]}
    elif name == "utilisation":
        ms = data["months"]
        if not ms:
            ans["text"] = "There is no utilisation data for that period."
            return ans
        last = ms[-1] if not label else ms[-1]
        ans["text"] = (f"Overall utilisation for {_d(data['from'])} – {_d(data['to'])} is {data['overall_utilisation_pct']}% (actual days ÷ capacity days). " +
                       (f"{last['month']}: planned {last['planned_days']}, actual {last['actual_days']}, capacity {last['capacity_days']} days, so {last['utilization_pct']}%." if len(ms) == 1 else "Per month:"))
        if len(ms) > 1:
            ans["table"] = {"columns": ["Month", "Planned", "Actual", "Capacity", "Utilisation"], "rows": [[m["month"], m["planned_days"], m["actual_days"], m["capacity_days"], f"{m['utilization_pct']}%"] for m in ms]}
    return ans


def answer(db: Session, user: User, text: str, context: dict | None) -> dict:
    """Full rule-based answer. Returns {text, table, sources, lookups, context, suggestions?}."""
    role = role_of(user)
    u = understand(db, user, text, context)
    if u["kind"] == "say":
        return {"text": u["text"], "table": None, "sources": [], "lookups": [], "context": context, "suggestions": SUGGESTIONS[role] if u.get("help") else []}
    if u["kind"] == "unknown":
        return {"text": "I didn't quite catch that. I can answer questions about your bookings, reports, pending work, holidays" +
                (", leave" if role != "requester" else "") + ". Try one of these:", "table": None, "sources": [], "lookups": [], "context": context, "suggestions": SUGGESTIONS[role]}
    try:
        data = lookups.run(db, user, u["name"], u["params"])
    except LookupError_ as e:
        return {"text": str(e), "table": None, "sources": [], "lookups": [u["name"]], "context": context, "suggestions": []}
    out = render(u["name"], data, user, u.get("label", ""))
    out.update({"sources": [lookups.LOOKUPS[u["name"]].source], "lookups": [u["name"]], "suggestions": [], "context": {"intent": u["name"], "params": u["params"]}})
    return out
