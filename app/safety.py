"""Safety envelope: the one place where mutations are committed.

A mutating tool never writes anything itself. It returns a Plan (what to write, what to
log). The envelope then persists the files atomically and appends the audit record, so no
tool can forget to log, and a refused or dry-run call can never leave a trace.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .security import Identity
from .storage import Store


@dataclass
class Plan:
    data: dict                                    # what the caller gets back
    writes: dict[str, Any] = field(default_factory=dict)   # dataset name -> new content
    audit: dict | None = None                     # None => nothing to commit (dry run / duplicate)


def commit(store: Store, tool: str, who: Identity, plan: Plan) -> dict:
    if plan.audit is not None:
        for name, content in plan.writes.items():
            store.save(name, content)
        store.append_log({
            "ts": store.now().isoformat(),
            "tool": tool,
            "caller_id": who.caller_id,
            "role": who.role,
            "status": "ok",
            **plan.audit,
        })
    return plan.data
