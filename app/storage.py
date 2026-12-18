
"""Storage backed by local JSON files or Supabase PostgreSQL."""
from __future__ import annotations

import json
import os
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse, unquote

try:
    import fcntl
except ImportError:
    fcntl = None

ROOT = Path(__file__).resolve().parent.parent
DATASETS = ["students", "parents", "coaches", "roadmaps", "sessions", "progress_logs", "faqs"]
RUNTIME = ["tasks", "feedback"]


class Store:
    def __init__(self, data_dir=None, state_dir=None, log_path=None):
        self.data_dir = Path(data_dir or os.environ.get("NEXORA_DATA_DIR", ROOT / "data"))
        self.state_dir = Path(state_dir or os.environ.get("NEXORA_STATE_DIR", ROOT / "state"))
        self.log_path = Path(log_path or os.environ.get("NEXORA_LOG_PATH", ROOT / "actions_log.jsonl"))
        self._rlock = threading.RLock()

        # Local storage remains the default, including during tests.
        self.backend = os.environ.get("NEXORA_STORAGE_BACKEND", "local").lower()

        if self.backend == "supabase":
            self.database_url = os.environ.get("DATABASE_URL")
            if not self.database_url:
                raise RuntimeError("DATABASE_URL is required for Supabase storage")
            parsed = urlparse(self.database_url)
            if not parsed.hostname or not parsed.username or not parsed.password:
                raise ValueError("Invalid DATABASE_URL")
            self.db_config = {
                "host": parsed.hostname,
                "port": parsed.port or 5432,
                "database": parsed.path.lstrip("/") or "postgres",
                "user": unquote(parsed.username),
                "password": unquote(parsed.password),
                "ssl_context": True,
            }
            self._initialize_database()
        elif self.backend == "local":
            if not all((self.state_dir / f"{n}.json").exists() for n in DATASETS + RUNTIME):
                self.reset()
        else:
            raise ValueError("NEXORA_STORAGE_BACKEND must be local or supabase")

    def _connect(self):
        import pg8000
        return pg8000.connect(**self.db_config)

    def _initialize_database(self):
        conn = self._connect()
        try:
            cur = conn.cursor()
            cur.execute("SELECT name FROM public.nexora_state")
            existing = {row[0] for row in cur.fetchall()}
            cur.close()
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

        if not all(name in existing for name in DATASETS + RUNTIME):
            self.reset()

    @contextmanager
    def locked(self):
        with self._rlock:
            if self.backend == "supabase":
                yield
            else:
                self.state_dir.mkdir(parents=True, exist_ok=True)
                with open(self.state_dir / ".lock", "a") as fh:
                    if fcntl:
                        fcntl.flock(fh, fcntl.LOCK_EX)
                    try:
                        yield
                    finally:
                        if fcntl:
                            fcntl.flock(fh, fcntl.LOCK_UN)

    def load(self, name: str) -> Any:
        if name not in DATASETS + RUNTIME:
            raise ValueError(f"Unknown dataset: {name}")

        if self.backend == "supabase":
            conn = self._connect()
            try:
                cur = conn.cursor()
                cur.execute(
                    "SELECT data::text FROM public.nexora_state WHERE name = %s",
                    (name,),
                )
                row = cur.fetchone()
                cur.close()
                if row is None:
                    raise FileNotFoundError(f"Dataset not found: {name}")
                return json.loads(row[0])
            finally:
                conn.close()

        return json.loads(
            (self.state_dir / f"{name}.json").read_text(encoding="utf-8")
        )

    def save(self, name: str, obj: Any) -> None:
        if name not in DATASETS + RUNTIME:
            raise ValueError(f"Unknown dataset: {name}")

        if self.backend == "supabase":
            conn = self._connect()
            try:
                cur = conn.cursor()
                cur.execute(
                    """
                    INSERT INTO public.nexora_state (name, data)
                    VALUES (%s, %s::jsonb)
                    ON CONFLICT (name)
                    DO UPDATE SET data = EXCLUDED.data
                    """,
                    (name, json.dumps(obj, ensure_ascii=False)),
                )
                cur.close()
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()
            return

        self._atomic_write(
            self.state_dir / f"{name}.json",
            json.dumps(obj, indent=2, ensure_ascii=False),
        )

    def now(self) -> datetime:
        meta = json.loads(
            (self.data_dir / "meta.json").read_text(encoding="utf-8")
        )
        return datetime.fromisoformat(meta["now"])

    def append_log(self, entry: dict) -> None:
        if self.backend == "supabase":
            conn = self._connect()
            try:
                cur = conn.cursor()
                cur.execute(
                    "INSERT INTO public.nexora_audit_log (entry) VALUES (%s::jsonb)",
                    (json.dumps(entry, ensure_ascii=False),),
                )
                cur.close()
                conn.commit()
            except Exception:
                conn.rollback()
                raise
            finally:
                conn.close()
            return

        with open(self.log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
            fh.flush()
            os.fsync(fh.fileno())

    def read_log(self) -> list[dict]:
        if self.backend == "supabase":
            conn = self._connect()
            try:
                cur = conn.cursor()
                cur.execute(
                    "SELECT entry::text FROM public.nexora_audit_log ORDER BY id"
                )
                rows = cur.fetchall()
                cur.close()
                return [json.loads(row[0]) for row in rows]
            finally:
                conn.close()

        if not self.log_path.exists():
            return []
        return [
            json.loads(line)
            for line in self.log_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]

    def reset(self) -> None:
        with self.locked():
            if self.backend == "supabase":
                conn = self._connect()
                try:
                    cur = conn.cursor()
                    for name in DATASETS:
                        content = json.loads(
                            (self.data_dir / f"{name}.json").read_text(encoding="utf-8")
                        )
                        cur.execute(
                            """
                            INSERT INTO public.nexora_state (name, data)
                            VALUES (%s, %s::jsonb)
                            ON CONFLICT (name)
                            DO UPDATE SET data = EXCLUDED.data
                            """,
                            (name, json.dumps(content, ensure_ascii=False)),
                        )

                    for name in RUNTIME:
                        cur.execute(
                            """
                            INSERT INTO public.nexora_state (name, data)
                            VALUES (%s, '[]'::jsonb)
                            ON CONFLICT (name)
                            DO UPDATE SET data = EXCLUDED.data
                            """,
                            (name,),
                        )

                    cur.execute("DELETE FROM public.nexora_audit_log")
                    cur.close()
                    conn.commit()
                except Exception:
                    conn.rollback()
                    raise
                finally:
                    conn.close()
                return

            for name in DATASETS:
                content = (self.data_dir / f"{name}.json").read_text(encoding="utf-8")
                self._atomic_write(self.state_dir / f"{name}.json", content)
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
        os.replace(tmp, path)
