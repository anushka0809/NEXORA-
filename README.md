# NEXORA: Secure AI Agent Tool Infrastructure

Eight tools behind `POST /tools/{name}`, for the Alcovia assistant. Python 3.12, FastAPI, Pydantic, JSON files.

## Run
```bash
pip install -r requirements.txt
uvicorn app.main:app --port 8000      # GET /tools, POST /tools/{name}, POST /reset, docs at /docs
pytest -q                             # 86 tests, ~1s
```
Working copies live in `state/` (created on first start); `data/` is never modified. The audit log is `actions_log.jsonl`.

## Design (rules live in one place each)
`security.py` who may touch which student · `scheduling.py` reschedule rules · `safety.py` the only place that
persists and logs (tools return a `Plan`; refused, dry-run and duplicate calls leave no trace) · `tools.py` the
eight tools + Pydantic argument models (also the source of the `GET /tools` schemas) · `storage.py` atomic writes + lock.

## What I found in the data, and what I did
- **Stale duplicate FAQs**: F002/F017 (reschedule) and F003/F018 (refund) contradict each other. Only the newest of
  each question is returned, and the reschedule rules use F017 (12h notice, 3 per month).
- **Internal FAQs** (F020, F021) are returned to coaches only. Same for session `internal_note`.
- **Mixed timezones** (`Z` and `+05:30`): all starts are compared as instants and returned in IST.
- **Dirty data**: log L010 has `st003` (matched case-insensitively); ST011's name is ` aarav khanna` (returned as "Aarav Khanna").
- **S006** is `scheduled` but in the past (its note says it happened). It shows under `past`, is not `upcoming`, can't be moved, and its status is reported as stored, not rewritten.
- **S009** is cancelled: in neither filter, listed when `status` is omitted, can't be rescheduled.
- **ST015** has no roadmap → `not_found` rather than an empty roadmap.
- `meta.json` is the only clock (`now` = 2026-12-21T10:00+05:30).

## Assumptions
- Identity: `caller_id` must exist **and** match `role`; parent/coach links must appear on both records. Unknown ids → `not_found`,
  someone else's → `forbidden`. `args` with unknown keys (e.g. a smuggled `role`) → `invalid_request`.
- If `student_id` is omitted: used when the caller has exactly one student, otherwise `needs_clarification`.
- Reschedule is refused when: not `scheduled`, <12h to the *current* start, new time past or equal to now, no UTC offset
  (`needs_clarification`), in the 30 Dec–3 Jan break (F016), overlaps the student's or mentor's other session, or the student
  already moved 3 different sessions this month. Teens, parents and coaches (within scope) may reschedule. `dry_run: true` previews.
- `escalate_to_coach.reason` is an enum (see `GET /tools`). An identical repeat returns the existing task, with no second log line.
- The audit log stores ids and before/after values, not feedback or summary text.
- `GET /tools` returns a bare JSON list. Tool errors use HTTP 200 with `ok:false`; an unknown tool is 404.
- Not done: coach availability (not in the data) and alternative-time suggestions, so none are offered.
