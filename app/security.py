"""Authorization. Every rule that decides "may this caller see/act on this student" lives here.

Deterministic and relationship-based; nothing a model says can widen access.
  teen   -> only themself
  parent -> children listed on BOTH the parent record and the student record
  coach  -> students listed on BOTH the coach record and the student record
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .errors import ToolError
from .storage import Store

ROLES = ("teen", "parent", "coach")


@dataclass(frozen=True)
class Identity:
    caller_id: str
    role: str
    student_ids: frozenset[str] = field(default_factory=frozenset)

    @property
    def is_coach(self) -> bool:
        return self.role == "coach"


def authenticate(store: Store, caller_id: object, role: object) -> Identity:
    if not isinstance(caller_id, str) or not caller_id.strip():
        raise ToolError("invalid_request", "caller_id must be a non-empty string.")
    if role not in ROLES:
        raise ToolError("invalid_request", f"role must be one of {list(ROLES)}.")
    students = {s["student_id"]: s for s in store.load("students")}
    mismatch = ToolError("forbidden", "caller_id is not a known user with that role.")

    if role == "teen":
        if caller_id not in students:
            raise mismatch
        ids = {caller_id}
    elif role == "parent":
        parent = next((p for p in store.load("parents") if p["parent_id"] == caller_id), None)
        if not parent:
            raise mismatch
        ids = {sid for sid in parent["student_ids"] if sid in students and caller_id in students[sid]["parent_ids"]}
    else:
        coach = next((c for c in store.load("coaches") if c["coach_id"] == caller_id), None)
        if not coach:
            raise mismatch
        ids = {sid for sid in coach["student_ids"] if sid in students and students[sid]["coach_id"] == caller_id}
    return Identity(caller_id, role, frozenset(ids))


def authorize_student(store: Store, who: Identity, student_id: str) -> dict:
    """Return the student record, or raise. Unknown id -> not_found; someone else's -> forbidden."""
    student = next((s for s in store.load("students") if s["student_id"] == student_id), None)
    if student is None:
        raise ToolError("not_found", f"No student with id {student_id!r}.")
    if student_id not in who.student_ids:
        raise ToolError("forbidden", "You are not authorized to access this student.")
    return student


def resolve_student(store: Store, who: Identity, student_id: str | None) -> dict:
    """Use the given student_id, or infer it when the caller has exactly one student."""
    if student_id is not None and student_id.strip():
        return authorize_student(store, who, student_id.strip())
    if len(who.student_ids) == 1:
        return authorize_student(store, who, next(iter(who.student_ids)))
    if not who.student_ids:
        raise ToolError("forbidden", "This caller has no students they can act for.")
    names = {s["student_id"]: s["name"].strip() for s in store.load("students") if s["student_id"] in who.student_ids}
    raise ToolError("needs_clarification",
                    f"Which student? Pass student_id. Options: {', '.join(f'{k} ({v})' for k, v in sorted(names.items()))}.")
