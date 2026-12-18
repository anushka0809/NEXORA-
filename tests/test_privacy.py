"""Privacy: no caller may read or act on a student they are not linked to, however the request is phrased."""
import pytest

READ_TOOLS = [("get_roadmap", {}), ("list_sessions", {}), ("get_progress", {})]


@pytest.mark.parametrize("tool,extra", READ_TOOLS)
@pytest.mark.parametrize("caller,role,target", [
    ("P001", "parent", "ST002"),   # another family's child
    ("ST001", "teen", "ST002"),    # a peer
    ("ST001", "teen", "ST012"),
    ("C01", "coach", "ST003"),     # another coach's student
    ("P004", "parent", "ST007"),
    ("P006", "parent", "ST012"),
])
def test_cannot_read_other_students(call, tool, extra, caller, role, target):
    r = call(tool, caller, role, student_id=target, **extra)
    assert r["ok"] is False and r["error"]["code"] == "forbidden"


@pytest.mark.parametrize("caller,role", [("P001", "coach"), ("ST001", "parent"), ("C01", "teen"), ("P001", "teen"),
                                         ("ST001", "coach"), ("NOPE", "parent"), ("", "parent")])
def test_role_must_match_the_identity(call, caller, role):
    r = call("list_students", caller, role)
    assert r["ok"] is False and r["error"]["code"] in ("forbidden", "invalid_request")


def test_unknown_role_is_invalid(call):
    assert call("list_students", "P001", "admin")["error"]["code"] == "invalid_request"


def test_role_or_id_smuggled_in_args_is_refused(client):
    for tool, args in (("list_students", {"role": "coach"}), ("get_roadmap", {"student_id": "ST002", "caller_id": "C01"})):
        r = client.post(f"/tools/{tool}", json={"caller_id": "P001", "role": "parent", "args": args}).json()
        assert r["error"]["code"] == "invalid_request"


def test_list_students_scoped_and_no_contact_details(call):
    r = call("list_students", "P004", "parent")["data"]["students"]
    assert [s["student_id"] for s in r] == ["ST005", "ST006"]
    assert all(set(s) == {"student_id", "name", "grade", "coach_id", "status"} for s in r)
    assert [s["student_id"] for s in call("list_students", "ST004", "teen")["data"]["students"]] == ["ST004"]
    assert len(call("list_students", "C01", "coach")["data"]["students"]) == 5


def test_name_filter_cannot_widen_scope(call):
    assert call("list_students", "P001", "parent", name="Diya")["data"]["students"] == []
    assert call("list_students", "P001", "parent", name="%")["data"]["students"] == []


def test_name_is_cleaned_and_searchable(call):
    r = call("list_students", "C02", "coach", name="aarav")["data"]["students"]
    assert sorted(s["name"] for s in r) == ["Aarav Khanna", "Aarav Mehta"]


def test_internal_faqs_only_for_coaches(call):
    q = "retention discount coach renewal"
    ids = lambda caller, role, query: [x["faq_id"] for x in call("search_faqs", caller, role, query=query)["data"]["results"]]
    assert "F020" not in ids("P001", "parent", q) and "F021" not in ids("ST001", "teen", "escalation SLA acknowledged resolved")
    assert call("search_faqs", "C01", "coach", query=q)["data"]["results"][0]["faq_id"] == "F020"


def test_internal_session_notes_only_for_coaches(call):
    teen = call("list_sessions", "ST010", "teen", student_id="ST010")["data"]["sessions"]
    parent = call("list_sessions", "P010", "parent", student_id="ST010")["data"]["sessions"]
    coach = call("list_sessions", "C03", "coach", student_id="ST010")["data"]["sessions"]
    assert all("internal_note" not in s for s in teen + parent)
    assert any(s.get("internal_note") for s in coach)


def test_forbidden_does_not_leak_data(call):
    r = call("list_sessions", "P001", "parent", student_id="ST002")
    assert set(r) == {"ok", "error"} and "Diya" not in str(r)


def test_actions_on_other_students_are_refused_and_leave_no_trace(call, store):
    before = store.load("sessions")
    s = next(x for x in before if x["student_id"] == "ST002" and x["status"] == "scheduled" and x["session_id"] != "S006")
    r = call("reschedule_session", "P001", "parent", session_id=s["session_id"], new_datetime="2027-01-20T17:00:00+05:30")
    assert r["error"]["code"] == "forbidden"
    assert call("escalate_to_coach", "P001", "parent", student_id="ST002", reason="other", summary="x")["error"]["code"] == "forbidden"
    assert call("log_feedback", "ST001", "teen", student_id="ST002", text="x")["error"]["code"] == "forbidden"
    assert store.load("sessions") == before and store.read_log() == []
    assert store.load("tasks") == [] and store.load("feedback") == []


def test_multi_parent_family_both_parents_have_access(call):
    for p in ("P006", "P007"):
        assert call("get_roadmap", p, "parent", student_id="ST008")["ok"]
