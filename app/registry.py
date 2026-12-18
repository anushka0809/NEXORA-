"""Tool registry: names, model-facing descriptions, schemas, and the single dispatch path."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from pydantic import BaseModel, ValidationError

from . import tools as t
from .errors import ToolError
from .safety import Plan, commit
from .security import authenticate
from .storage import Store


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    model: type[BaseModel]
    handler: Callable
    mutating: bool = False


TOOLS: list[Tool] = [
    Tool("list_students",
         "List the students this caller can act for: a teen sees only themself, a parent sees their children, a coach sees "
         "their assigned students. Call this first when you need a student_id or when the user refers to a student by "
         "name. Optional `name` filters by part of the name. Never returns other families' students; an empty list means "
         "no match. Errors: invalid_request (bad arguments).",
         t.ListStudentsArgs, t.list_students),
    Tool("get_roadmap",
         "Get a student's roadmap: goals, each with milestones (title, status done/in_progress/not_started, due_date). "
         "Use for 'what is left?' or 'how are the goals going?'. Statuses are reported as stored, not guessed. "
         "Errors: forbidden (not your student), not_found (unknown student, or the student has no roadmap yet), "
         "needs_clarification (several students and no student_id given).",
         t.GetRoadmapArgs, t.get_roadmap),
    Tool("list_sessions",
         "List a student's mentor sessions, earliest first, with mentor, start time (IST), duration, status and the "
         "family-facing summary. status='upcoming' for sessions yet to happen, 'past' for ones that have started; omit "
         "for all including cancelled. Use this to find a session_id before rescheduling. "
         "Errors: forbidden, not_found, needs_clarification.",
         t.ListSessionsArgs, t.list_sessions),
    Tool("get_progress",
         "Get a student's dated progress log entries (written by coaches), earliest first. Optional `from`/`to` "
         "(YYYY-MM-DD, inclusive) limit the date range. Returns entries only; it does not score or interpret them. "
         "An empty list means no entries in that range. "
         "Errors: forbidden, not_found, invalid_request (bad date or from after to), needs_clarification.",
         t.GetProgressArgs, t.get_progress),
    Tool("search_faqs",
         "Search the programme FAQs (sessions, rescheduling rules, refunds, payments, workshops, support hours, privacy). "
         "Best match first. Only current answers are returned, and coach-only entries appear only for coaches. Prefer this "
         "over guessing policy. An empty list means the FAQs do not cover the question; say so rather than inventing an "
         "answer. Errors: invalid_request (empty query).",
         t.SearchFaqsArgs, t.search_faqs),
    Tool("reschedule_session",
         "Move a scheduled session to a new time. ACTION: changes the family's calendar, so confirm the exact new time with "
         "the user first and never choose a time on their behalf. new_datetime needs a UTC offset (e.g. +05:30). Refused "
         "when: the session is not scheduled, has less than 12 hours' notice, the new time is in the past, falls in the "
         "30 Dec-3 Jan break, overlaps another session of the student or mentor, or the student already rescheduled 3 "
         "sessions this month. Set dry_run=true to check without changing anything. "
         "Errors: forbidden, not_found, invalid_request (read the message: it names the rule), needs_clarification (no "
         "timezone offset).",
         t.RescheduleArgs, t.reschedule_session, mutating=True),
    Tool("escalate_to_coach",
         "Create a task for the student's coach when the request needs a human: changing mentor, pausing, refunds, "
         "complaints, concerns about progress or wellbeing, or anything no other tool can do. ACTION: it is recorded "
         "but nothing is sent to anyone. Choose `reason` from the enum and write a self-contained `summary`. Sending the "
         "identical request twice returns the existing task. "
         "Errors: forbidden, not_found, invalid_request, needs_clarification.",
         t.EscalateArgs, t.escalate_to_coach, mutating=True),
    Tool("log_feedback",
         "Record feedback or a complaint from the caller about a student's programme experience (a workshop, a mentor, "
         "the app). ACTION: stored for the team; it does not notify anyone or fix the issue, so use escalate_to_coach if "
         "someone must act. Pass the caller's own words in `text`. "
         "Errors: forbidden, not_found, invalid_request (empty or over 2000 characters), needs_clarification.",
         t.LogFeedbackArgs, t.log_feedback, mutating=True),
]
BY_NAME = {tool.name: tool for tool in TOOLS}


def describe_tools() -> list[dict]:
    out = []
    for tool in TOOLS:
        schema = tool.model.model_json_schema(by_alias=True)
        schema.pop("title", None)
        for prop in schema.get("properties", {}).values():
            prop.pop("title", None)
        out.append({"name": tool.name, "description": tool.description, "mutating": tool.mutating,
                    "input_schema": schema, "parameters": schema})  # `parameters` kept as an alias for OpenAI-style readers
    return out


def run_tool(store: Store, name: str, body: object) -> dict:
    """Validate -> authenticate -> authorize/execute -> (envelope commit). Never raises; returns the envelope."""
    try:
        tool = BY_NAME.get(name)
        if tool is None:
            raise ToolError("not_found", f"Unknown tool {name!r}. See GET /tools for the available tools.")
        if not isinstance(body, dict):
            raise ToolError("invalid_request", "Request body must be a JSON object with caller_id, role and args.")
        raw_args = body.get("args", {})
        if raw_args is None:
            raw_args = {}
        if not isinstance(raw_args, dict):
            raise ToolError("invalid_request", "args must be a JSON object.")
        with store.locked():
            who = authenticate(store, body.get("caller_id"), body.get("role"))
            try:
                args = tool.model.model_validate(raw_args)
            except ValidationError as exc:
                msg = "; ".join(f"{'.'.join(map(str, e['loc'])) or 'args'}: {e['msg']}" for e in exc.errors())
                raise ToolError("invalid_request", f"Invalid arguments: {msg}")
            result = tool.handler(store, store.now(), who, args)
            data = commit(store, tool.name, who, result) if isinstance(result, Plan) else result
        return {"ok": True, "data": data}
    except ToolError as err:
        return {"ok": False, "error": {"code": err.code, "message": err.message}}
