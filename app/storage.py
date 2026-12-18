"""JSON storage with atomic writes, a process+file lock, and reset.

`data/` is the pristine dataset and is never modified. Working copies live in `state/`,
so POST /reset can always restore the original. Runtime records (tasks, feedback) and
the append-only audit log live beside it.
"""
from __future__ import annotations

import json
import os
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

try:  # POSIX file lock so several worker processes cannot interleave writes
    import fcntl
except ImportError:  # pragma: no cover (Windows)
    fcntl = None

ROOT = Path(__file__).resolve().parent.parent
DATASETS = ["students", "parents", "coaches", "roadmaps", "sessions", "progress_logs", "faqs"]
RUNTIME = ["tasks", "feedback"]  # created empty, grow through action tools


class Store:
    def __init__(self, data_dir: Path | None = None, state_dir: Path | None = None, log_path: Path | None = None):
        self.data_dir = Path(data_dir or os.environ.get("NEXORA_DATA_DIR", ROOT / "data"))
        self.state_dir = Path(state_dir or os.environ.get("NEXORA_STATE_DIR", ROOT / "state"))
        self.log_path = Path(log_path or os.environ.get("NEXORA_LOG_PATH", ROOT / "actions_log.jsonl"))
        self._rlock = threading.RLock()
        if not all((self.state_dir / f"{n}.json").exists() for n in DATASETS + RUNTIME):
            self.reset()

    # ---- locking -------------------------------------------------------
    @contextmanager
    def locked(self):
        with self._rlock:
            self.state_dir.mkdir(parents=True, exist_ok=True)
            with open(self.state_dir / ".lock", "a") as fh:
                if fcntl:
                    fcntl.flock(fh, fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    if fcntl:
                        fcntl.flock(fh, fcntl.LOCK_UN)

    # ---- reads / writes ------------------------------------------------
    def load(self, name: str) -> Any:
        return json.loads((self.state_dir / f"{name}.json").read_text(encoding="utf-8"))

    def save(self, name: str, obj: Any) -> None:
        self._atomic_write(self.state_dir / f"{name}.json", json.dumps(obj, indent=2, ensure_ascii=False))

    def now(self) -> datetime:
        """The only clock in the system: meta.json, never the system clock."""
        meta = json.loads((self.data_dir / "meta.json").read_text(encoding="utf-8"))
        return datetime.fromisoformat(meta["now"])

    # ---- audit log -----------------------------------------------------
    def append_log(self, entry: dict) -> None:
        with open(self.log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
            fh.flush()
            os.fsync(fh.fileno())

    def read_log(self) -> list[dict]:
        if not self.log_path.exists():
            return []
        return [json.loads(line) for line in self.log_path.read_text(encoding="utf-8").splitlines() if line.strip()]

    # ---- reset ---------------------------------------------------------
    def reset(self) -> None:
        with self.locked():
            for name in DATASETS:
                text = (self.data_dir / f"{name}.json").read_text(encoding="utf-8")
                self._atomic_write(self.state_dir / f"{name}.json", text)
            for name in RUNTIME:
                self.save(name, [])
            self._atomic_write(self.log_path, "")

    @staticmethod
    def _atomic_write(path: Path, text: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)  # atomic on POSIX and Windows
