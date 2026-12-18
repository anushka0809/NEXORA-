# 🚀 NEXORA

### Secure AI Agent Tool Infrastructure

NEXORA is a secure, modular AI agent tool infrastructure built with Python, FastAPI and Pydantic. It provides eight tools for student management, mentorship operations, scheduling, progress tracking and feedback management.

## 📊 Project Metrics

| 🧩 AI Tools | 🧪 Tests Passed | 🌐 API Endpoints | 📁 Files |
| :---------: | :-------------: | :--------------: | :------: |
|    **8**    |      **86**     |       **4**      |  **27**  |

## ✨ Core Capabilities

- 🔐 **Access Control** — Role-based authorization and student-level privacy.
- 🤖 **AI Tool Infrastructure** — Eight registered tools with structured schemas.
- 📅 **Smart Scheduling** — Rescheduling validation, time restrictions and conflict detection.
- 📈 **Student Intelligence** — Roadmaps, progress tracking and session information.
- 🧾 **Auditability** — Centralized mutation handling and action logging.
- 💾 **Data Integrity** — Atomic JSON writes, locking and reset functionality.

## 🛠️ Technology Stack

| Technology  | Role                   |
| :---------- | :--------------------- |
| Python 3.12 | Backend language       |
| FastAPI     | REST API               |
| Pydantic    | Validation and schemas |
| JSON        | Data persistence       |
| Pytest      | Automated testing      |

## 🧩 Available Tools

| Tool                 | Description                                 |
| :------------------- | :------------------------------------------ |
| `list_students`      | Lists accessible students                   |
| `get_roadmap`        | Retrieves learning roadmaps                 |
| `list_sessions`      | Lists sessions with filters                 |
| `get_progress`       | Retrieves student progress                  |
| `search_faqs`        | Permission-aware FAQ search                 |
| `reschedule_session` | Validates and reschedules sessions          |
| `escalate_to_coach`  | Creates or retrieves escalation tasks       |
| `log_feedback`       | Records feedback through controlled actions |

## 🏗️ Architecture

```mermaid
flowchart TD
    A["AI Agent / Client"] --> B["FastAPI"]
    B --> C["Tool Registry"]
    C --> D["Tool Execution"]
    D --> E["Security Validation"]
    E --> F["Business Rules"]
    F --> G["Safety & Action Plan"]
    G --> H["Storage Layer"]
    H --> I[("Working State")]
    G --> J[("Audit Log")]
    K[("Original Data")] --> H
```

**Modular responsibilities**

| Module          | Responsibility                       |
| :-------------- | :----------------------------------- |
| `main.py`       | API endpoints                        |
| `registry.py`   | Tool registration                    |
| `tools.py`      | Tool definitions and Pydantic models |
| `security.py`   | Identity and access control          |
| `scheduling.py` | Scheduling rules                     |
| `safety.py`     | Mutation and audit workflow          |
| `storage.py`    | Atomic persistence and locking       |
| `errors.py`     | Error handling                       |

## 🔒 Security & Scheduling

- Caller ID must exist and match the declared role.
- Parent and coach relationships are validated against both records.
- Unauthorized student access is rejected.
- Unknown request arguments are rejected.
- Internal FAQs and session notes are coach-only.
- Dry-run, refused and duplicate operations leave no additional audit trace.
- Rescheduling requires at least 12 hours' notice before the current session.
- New times must be in the future and include a UTC offset.
- Holiday restrictions, student/mentor conflicts and monthly rescheduling limits are enforced.

## 📂 Project Structure

```text
nexora/
├── app/
│   ├── main.py
│   ├── errors.py
│   ├── registry.py
│   ├── safety.py
│   ├── scheduling.py
│   ├── security.py
│   ├── storage.py
│   └── tools.py
├── data/
│   ├── coaches.json
│   ├── faqs.json
│   ├── meta.json
│   ├── parents.json
│   ├── progress_logs.json
│   ├── roadmaps.json
│   ├── sample_calls.json
│   ├── sessions.json
│   └── students.json
├── tests/
├── .gitignore
├── README.md
└── requirements.txt
```

## ⚙️ Setup & Execution

**1. Clone**

```bash
git clone https://github.com/anushka0809/NEXORA-.git
cd NEXORA-
```

**2. Install dependencies**

```bash
pip install -r requirements.txt
```

**3. Run the application**

```bash
python -m uvicorn app.main:app --port 8000
```

**4. Run tests** (in a separate terminal)

```bash
python -m pytest -p no:hypothesispytest
```

| Endpoint   | URL                            |
| :--------- | :----------------------------- |
| API        | `http://127.0.0.1:8000`        |
| Swagger UI | `http://127.0.0.1:8000/docs`   |
| Health     | `http://127.0.0.1:8000/health` |

## 💾 Data & Persistence

| Component           | Purpose                           |
| :------------------ | :-------------------------------- |
| `data/`             | Original datasets; never modified |
| `state/`            | Runtime working copies            |
| `actions_log.jsonl` | Committed action audit log        |
| `meta.json`         | Reference clock                   |

The reset endpoint restores working state from the original datasets. Mutations are centralized through the safety and storage layers.

## 🧪 Test Results



**Verified locally: 86 tests passed.**

## ⚠️ Data Handling & Limitations

- Conflicting duplicate FAQs are resolved using the latest applicable entries.
- Coach-only information is protected.
- Mixed timezone timestamps are compared as instants and returned in IST.
- Inconsistent student IDs and names are normalized where required.
- Past scheduled sessions are classified as past without rewriting stored status.
- Cancelled sessions cannot be rescheduled.
- Missing roadmaps return `not_found`.
- Coach availability and alternative-time suggestions are not implemented because the required availability data is unavailable.

## 📌 API Behavior

- `GET /tools` returns the registered tools and schemas.
- Tool-level errors use HTTP 200 with `ok: false`.
- Unknown tool names return HTTP 404.
- Missing `student_id` is inferred only when exactly one student is accessible.
- Duplicate escalation requests return the existing task without another audit entry.
- Audit logs store identifiers and before/after values, not feedback or summary text.

---

## 🔗 Repository



**NEXORA — Secure. Modular. Auditable.**
