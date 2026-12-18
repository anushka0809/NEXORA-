"""Date parsing and rescheduling rules. Pure functions: no I/O, easy to test."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from .errors import ToolError

IST = timezone(timedelta(hours=5, minutes=30))  # meta.json timezone is Asia/Kolkata
MIN_NOTICE = timedelta(hours=12)   # FAQ F017 (newest) supersedes F002's 24h
MAX_RESCHEDULES_PER_MONTH = 3      # FAQ F017 supersedes F002's 2
BREAK_START, BREAK_END = (12, 30), (1, 3)  # FAQ F016: no sessions 30 Dec - 3 Jan, every year


def parse_dt(value: str) -> datetime:
    """Parse stored data. Accepts 'Z'; naive values are assumed IST (the dataset's zone)."""
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=IST)


def parse_requested_dt(value: str) -> datetime:
    """Parse caller input. A time without a UTC offset is ambiguous, so we ask rather than guess."""
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        raise ToolError("invalid_request", "new_datetime must be an ISO 8601 datetime, e.g. 2026-12-28T17:30:00+05:30.")
    if "T" not in value and " " not in value.strip():
        raise ToolError("invalid_request", "new_datetime must include a time, not just a date.")
    if dt.tzinfo is None:
        raise ToolError("needs_clarification", "new_datetime has no timezone offset. Confirm the time and resend with an "
                        "offset, e.g. +05:30 for India.")
    return dt


def parse_date(value: str, name: str) -> date:
    try:
        if len(value) != 10:
            raise ValueError
        return date.fromisoformat(value)
    except ValueError:
        raise ToolError("invalid_request", f"{name} must be a date in YYYY-MM-DD format.")


def to_ist_iso(dt: datetime) -> str:
    return dt.astimezone(IST).isoformat()


def in_winter_break(dt: datetime) -> bool:
    d = dt.astimezone(IST)
    return (d.month, d.day) >= BREAK_START or (d.month, d.day) <= BREAK_END


def overlaps(a_start: datetime, a_min: int, b_start: datetime, b_min: int) -> bool:
    return a_start < b_start + timedelta(minutes=b_min) and b_start < a_start + timedelta(minutes=a_min)


def check_reschedule(session: dict, new_start: datetime, now: datetime, all_sessions: list[dict],
                     rescheduled_this_month: set[str]) -> list[str]:
    """Return the list of passed checks, or raise ToolError on the first rule that fails."""
    if session["status"] != "scheduled":
        raise ToolError("invalid_request", f"Session {session['session_id']} is {session['status']}; only scheduled "
                        "sessions can be rescheduled.")
    old_start = parse_dt(session["start"])
    if old_start <= now:
        raise ToolError("invalid_request", "This session's start time has already passed, so it cannot be rescheduled.")
    if old_start - now < MIN_NOTICE:
        raise ToolError("invalid_request", "Sessions need at least 12 hours' notice to reschedule; this one starts in "
                        "less than that. Ask the coach for help via escalate_to_coach.")
    if new_start <= now:
        raise ToolError("invalid_request", "new_datetime is in the past. Choose a future time.")
    if new_start == old_start:
        raise ToolError("invalid_request", "new_datetime is the same as the current start time; nothing to change.")
    if in_winter_break(new_start):
        raise ToolError("invalid_request", "There are no sessions from 30 December to 3 January (winter break).")
    for other in all_sessions:
        if other["session_id"] == session["session_id"] or other["status"] != "scheduled":
            continue
        clash_with = ("this student" if other["student_id"] == session["student_id"] else
                      "this mentor" if other["mentor_id"] == session["mentor_id"] else None)
        if clash_with and overlaps(new_start, session["duration_min"], parse_dt(other["start"]), other["duration_min"]):
            raise ToolError("invalid_request", f"That time overlaps another scheduled session for {clash_with}. "
                            "Choose a different time.")
    if session["session_id"] not in rescheduled_this_month and len(rescheduled_this_month) >= MAX_RESCHEDULES_PER_MONTH:
        raise ToolError("invalid_request", f"This student has already rescheduled {MAX_RESCHEDULES_PER_MONTH} sessions "
                        "this month, which is the limit. Use escalate_to_coach if this is urgent.")
    return ["scheduled_status", "notice_12h", "future_time", "no_winter_break", "no_overlap", "monthly_limit"]
