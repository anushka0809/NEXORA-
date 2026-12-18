"""The eight tools. Each handler takes (store, now, who, args) and returns a dict (read) or a Plan (write)."""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from . import scheduling as sch
from .errors import ToolError
from .safety import Plan
from .security import Identity, authorize_student, resolve_student
from .storage import Store


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)  # unknown keys are refused, no type coercion


STUDENT_ID = Field(None, description="Student id such as 'ST001'. Optional only when the caller has exactly one "
                                     "student; otherwise the tool asks which student (needs_clarification).")


# ---------- helpers ------------------------------------------------------
def clean_name(name: str) -> str:
    name = " ".join(name.split())
    return name.title() if name == name.lower() else name   # ' aarav khanna' -> 'Aarav Khanna'


def student_view(s: dict) -> dict:  # deliberately omits phone, parent ids, join date
    return {k: s[k] for k in ("student_id", "grade", "coach_id", "status")} | {"name": clean_name(s["name"])}


def session_view(s: dict, who: Identity) -> dict:
    out = {"session_id": s["session_id"], "student_id": s["student_id"], "type": s["type"],
           "mentor_name": s["mentor_name"], "start": sch.to_ist_iso(sch.parse_dt(s["start"])),
           "duration_min": s["duration_min"], "status": s["status"], "summary": s.get("summary_for_family") or None}
    if who.is_coach:  # internal notes are for coaches only
        out["internal_note"] = s.get("internal_note") or None
    return out


# ---------- list_students -------------------------------------------------
class ListStudentsArgs(_Args):
    name: str | None = Field(None, description="Optional case-insensitive part of a student's name.")


def list_students(store: Store, now, who: Identity, a: ListStudentsArgs) -> dict:
    needle = " ".join((a.name or "").lower().split())
    rows = [student_view(s) for s in store.load("students") if s["student_id"] in who.student_ids]
    rows = [r for r in rows if needle in r["name"].lower()]
    return {"students": sorted(rows, key=lambda r: r["student_id"])}


# ---------- get_roadmap ---------------------------------------------------
class GetRoadmapArgs(_Args):
    student_id: str | None = STUDENT_ID


def get_roadmap(store: Store, now, who: Identity, a: GetRoadmapArgs) -> dict:
    student = resolve_student(store, who, a.student_id)
    rm = next((r for r in store.load("roadmaps") if r["student_id"] == student["student_id"]), None)
    if rm is None:
        raise ToolError("not_found", f"{clean_name(student['name'])} has no roadmap yet, so there are no goals or "
                        "milestones to show.")
    return {"student_id": rm["student_id"], "updated_at": rm["updated_at"], "goals": rm["goals"]}


# ---------- list_sessions -------------------------------------------------
class ListSessionsArgs(_Args):
    student_id: str | None = STUDENT_ID
    status: Literal["upcoming", "past"] | None = Field(None, description="'upcoming' = scheduled and not yet started; "
                                                       "'past' = already started. Omit for all (including cancelled).")


def list_sessions(store: Store, now, who: Identity, a: ListSessionsArgs) -> dict:
    student = resolve_student(store, who, a.student_id)
    rows = [s for s in store.load("sessions") if s["student_id"] == student["student_id"]]
    if a.status == "upcoming":
        rows = [s for s in rows if s["status"] == "scheduled" and sch.parse_dt(s["start"]) >= now]
    elif a.status == "past":
        rows = [s for s in rows if s["status"] != "cancelled" and sch.parse_dt(s["start"]) < now]
    rows.sort(key=lambda s: sch.parse_dt(s["start"]))
    return {"sessions": [session_view(s, who) for s in rows]}


# ---------- get_progress --------------------------------------------------
class GetProgressArgs(_Args):
    student_id: str | None = STUDENT_ID
    from_: str | None = Field(None, alias="from", description="Inclusive start date, YYYY-MM-DD.")
    to: str | None = Field(None, description="Inclusive end date, YYYY-MM-DD.")


def get_progress(store: Store, now, who: Identity, a: GetProgressArgs) -> dict:
    student = resolve_student(store, who, a.student_id)
    lo = sch.parse_date(a.from_, "from") if a.from_ else None
    hi = sch.parse_date(a.to, "to") if a.to else None
    if lo and hi and lo > hi:
        raise ToolError("invalid_request", "'from' must not be after 'to'.")
    rows = []
    for e in store.load("progress_logs"):
        if e["student_id"].strip().upper() != student["student_id"]:  # one log has a lowercase id ('st003')
            continue
        d = sch.parse_date(e["date"], "date")
        if (lo is None or d >= lo) and (hi is None or d <= hi):
            rows.append({"log_id": e["log_id"], "student_id": student["student_id"], "date": e["date"], "text": e["text"]})
    rows.sort(key=lambda r: (r["date"], r["log_id"]))
    return {"entries": rows}


# ---------- search_faqs ---------------------------------------------------
class SearchFaqsArgs(_Args):
    query: str = Field(description="What the user wants to know, in plain words.")


_STOP = set("a an the is are was be do does did i we you my our your can how what when where why who to of in on for "
            "and or it me about with there this that if at by from".split())


def _tokens(text: str) -> set[str]:
    return {w[:-1] if len(w) > 3 and w.endswith("s") else w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in _STOP}


def search_faqs(store: Store, now, who: Identity, a: SearchFaqsArgs) -> dict:
    q = _tokens(a.query)
    if not a.query.strip():
        raise ToolError("invalid_request", "query must not be empty.")
    faqs = [f for f in store.load("faqs") if f.get("audience", "all") == "all" or who.is_coach]
    newest: dict[str, dict] = {}   # the same question appears twice with different answers: keep only the newest
    for f in faqs:
        key = " ".join(sorted(_tokens(f["question"])))
        if key not in newest or f["updated_at"] > newest[key]["updated_at"]:
            newest[key] = f
    scored = []
    for f in newest.values():
        qt, at = _tokens(f["question"]), _tokens(f["answer"]) | {f["category"]}
        score = 3 * len(q & qt) + len(q & at)
        if score:
            scored.append((score, f["updated_at"], f))
    scored.sort(key=lambda t: t[1], reverse=True)   # newest first on ties
    scored.sort(key=lambda t: -t[0])               # then best score first (stable)
    return {"results": [{k: f[k] for k in ("faq_id", "question", "answer", "updated_at")} for _, _, f in scored[:5]]}


# ---------- reschedule_session -------------------------------------------
class RescheduleArgs(_Args):
    session_id: str = Field(description="Session id such as 'S005'.")
    new_datetime: str = Field(description="New start as ISO 8601 WITH timezone offset, e.g. 2026-12-28T17:30:00+05:30.")
    dry_run: bool = Field(False, description="If true, check every rule and show the result without changing anything.")


def reschedule_session(store: Store, now, who: Identity, a: RescheduleArgs) -> Plan:
    sessions = store.load("sessions")
    session = next((s for s in sessions if s["session_id"] == a.session_id.strip()), None)
    if session is None:
        raise ToolError("not_found", f"No session with id {a.session_id!r}.")
    authorize_student(store, who, session["student_id"])
    new_start = sch.parse_requested_dt(a.new_datetime)
    month = now.strftime("%Y-%m")
    done = {e["session_id"] for e in store.read_log() if e["tool"] == "reschedule_session"
            and e["student_id"] == session["student_id"] and e["ts"][:7] == month}
    checks = sch.check_reschedule(session, new_start, now, sessions, done)
    before = sch.to_ist_iso(sch.parse_dt(session["start"]))
    updated = {**session, "start": sch.to_ist_iso(new_start)}
    data = {"session": session_view(updated, who)}
    if a.dry_run:
        return Plan(data={**data, "dry_run": True, "checks_passed": checks, "previous_start": before})
    return Plan(data=data,
                writes={"sessions": [updated if s is session else s for s in sessions]},
                audit={"student_id": session["student_id"], "session_id": session["session_id"],
                       "before": {"start": before}, "after": {"start": updated["start"]}})


# ---------- escalate_to_coach --------------------------------------------
REASONS = Literal["mentor_change", "session_issue", "schedule_change", "progress_concern", "pause_request",
                  "payment_or_refund", "complaint", "wellbeing_concern", "other"]


class EscalateArgs(_Args):
    student_id: str | None = STUDENT_ID
    reason: REASONS = Field(description="Category of the request. Pick the closest; use 'other' if none fit.")
    summary: str = Field(description="1-1000 characters: what the family asked for and any detail the coach needs.")


def escalate_to_coach(store: Store, now, who: Identity, a: EscalateArgs) -> Plan:
    student = resolve_student(store, who, a.student_id)
    summary = a.summary.strip()
    if not summary or len(summary) > 1000:
        raise ToolError("invalid_request", "summary must be between 1 and 1000 characters.")
    tasks = store.load("tasks")
    dup = next((t for t in tasks if (t["student_id"], t["reason"], t["summary"], t["created_by"]) ==
                (student["student_id"], a.reason, summary, who.caller_id)), None)
    if dup:  # duplicate-request protection: same request again returns the existing task, creates nothing
        return Plan(data={"task": _task_view(dup), "duplicate": True})
    task = {"task_id": f"T-{len(tasks) + 1:04d}", "student_id": student["student_id"], "coach_id": student["coach_id"],
            "reason": a.reason, "summary": summary, "created_by": who.caller_id, "created_at": now.isoformat(),
            "status": "open"}
    return Plan(data={"task": _task_view(task)}, writes={"tasks": [*tasks, task]},
                audit={"student_id": student["student_id"], "after": {"task_id": task["task_id"], "reason": a.reason,
                                                                      "coach_id": task["coach_id"]}})


def _task_view(t: dict) -> dict:
    return {k: t[k] for k in ("task_id", "student_id", "coach_id", "reason")}


# ---------- log_feedback --------------------------------------------------
class LogFeedbackArgs(_Args):
    student_id: str | None = STUDENT_ID
    text: str = Field(description="The feedback or complaint, in the caller's own words (1-2000 characters).")


def log_feedback(store: Store, now, who: Identity, a: LogFeedbackArgs) -> Plan:
    student = resolve_student(store, who, a.student_id)
    text = a.text.strip()
    if not text or len(text) > 2000:
        raise ToolError("invalid_request", "text must be between 1 and 2000 characters.")
    items = store.load("feedback")
    dup = next((f for f in items if (f["student_id"], f["text"], f["created_by"]) ==
                (student["student_id"], text, who.caller_id)), None)
    if dup:
        return Plan(data={"feedback": {"feedback_id": dup["feedback_id"], "student_id": dup["student_id"]}, "duplicate": True})
    fb = {"feedback_id": f"FB-{len(items) + 1:04d}", "student_id": student["student_id"], "text": text,
          "created_by": who.caller_id, "role": who.role, "created_at": now.isoformat()}
    return Plan(data={"feedback": {"feedback_id": fb["feedback_id"], "student_id": fb["student_id"]}},
                writes={"feedback": [*items, fb]},
                audit={"student_id": student["student_id"],  # the text itself stays out of the audit log
                       "after": {"feedback_id": fb["feedback_id"], "text_length": len(text)}})
