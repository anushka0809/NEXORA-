import pytest


def test_tools_endpoint_is_model_readable(client):
    tools = client.get("/tools").json()
    assert [t["name"] for t in tools] == ["list_students", "get_roadmap", "list_sessions", "get_progress", "search_faqs",
                                          "reschedule_session", "escalate_to_coach", "log_feedback"]
    for t in tools:
        assert len(t["description"]) > 80 and t["input_schema"]["type"] == "object"
    progress = next(t for t in tools if t["name"] == "get_progress")["input_schema"]["properties"]
    assert {"from", "to", "student_id"} <= set(progress)


def test_unknown_tool_and_bad_body(client):
    r = client.post("/tools/delete_everything", json={"caller_id": "C01", "role": "coach", "args": {}})
    assert r.status_code == 404 and r.json()["error"]["code"] == "not_found"
    r = client.post("/tools/list_students", content="not json")
    assert r.json()["error"]["code"] == "invalid_request"
    assert client.post("/tools/list_students", json=[1, 2]).json()["error"]["code"] == "invalid_request"


def test_missing_args_means_empty_args(client):
    r = client.post("/tools/list_students", json={"caller_id": "P001", "role": "parent"}).json()
    assert r["ok"]


@pytest.mark.parametrize("args", [{"student_id": 1}, {"student_id": ["ST001"]}, {"status": "soon"}, {"bogus": 1}])
def test_bad_arguments(call, args):
    assert call("list_sessions", "ST001", "teen", **args)["error"]["code"] == "invalid_request"


def test_student_id_inferred_or_clarified(call):
    assert call("get_roadmap", "ST001", "teen")["data"]["student_id"] == "ST001"
    assert call("get_roadmap", "P001", "parent")["data"]["student_id"] == "ST001"
    r = call("get_roadmap", "P004", "parent")
    assert r["error"]["code"] == "needs_clarification" and "ST005" in r["error"]["message"]
    assert call("list_sessions", "C01", "coach")["error"]["code"] == "needs_clarification"


def test_unknown_student_is_not_found(call):
    assert call("get_roadmap", "C01", "coach", student_id="ST999")["error"]["code"] == "not_found"


def test_student_without_roadmap_is_not_found_not_empty(call):
    r = call("get_roadmap", "P015", "parent", student_id="ST015")
    assert r["error"]["code"] == "not_found" and "no roadmap" in r["error"]["message"]


def test_progress_includes_lowercase_id_log_in_date_order(call):
    e = call("get_progress", "P003", "parent", student_id="ST003")["data"]["entries"]
    assert [x["log_id"] for x in e] == ["L010", "L009", "L011", "L012"]
    assert all(x["student_id"] == "ST003" and "logged_by" not in x for x in e)


def test_progress_range_inclusive_and_validated(call):
    r = call("get_progress", "P012", "parent", student_id="ST012", **{"from": "2026-12-05", "to": "2026-12-10"})
    assert [x["log_id"] for x in r["data"]["entries"]] == ["L046", "L047"]
    assert call("get_progress", "P012", "parent", student_id="ST012", **{"from": "2027-01-01"})["data"]["entries"] == []
    for bad in ({"from": "yesterday"}, {"to": "2026-13-45"}, {"from": "2026-12-10", "to": "2026-12-01"}, {"from": "2026-12-1"}):
        assert call("get_progress", "P012", "parent", student_id="ST012", **bad)["error"]["code"] == "invalid_request"


def test_sessions_sorted_mixed_timezones_and_status_filters(call):
    up = call("list_sessions", "ST007", "teen", student_id="ST007", status="upcoming")["data"]["sessions"]
    assert up and up[0]["session_id"] == "S007" and up[0]["start"] == "2026-12-21T11:30:00+05:30"  # Z -> IST
    starts = [s["start"] for s in up]
    assert starts == sorted(starts)
    allrows = call("list_sessions", "C01", "coach", student_id="ST002")["data"]["sessions"]
    past = call("list_sessions", "C01", "coach", student_id="ST002", status="past")["data"]["sessions"]
    assert "S006" in [s["session_id"] for s in past]            # stale 'scheduled' in the past is not 'upcoming'
    assert "S006" not in [s["session_id"] for s in call("list_sessions", "C01", "coach", student_id="ST002", status="upcoming")["data"]["sessions"]]
    assert len(allrows) >= len(past)


def test_cancelled_session_in_neither_filter(call):
    ids = lambda st: [s["session_id"] for s in call("list_sessions", "P005", "parent", student_id="ST004", status=st)["data"]["sessions"]]
    assert "S009" not in ids("upcoming") and "S009" not in ids("past")
    assert "S009" in [s["session_id"] for s in call("list_sessions", "P005", "parent", student_id="ST004")["data"]["sessions"]]


def test_faq_returns_current_answer_only(call):
    r = call("search_faqs", "P001", "parent", query="how do I reschedule a session")["data"]["results"]
    assert r[0]["faq_id"] == "F017" and "F002" not in [x["faq_id"] for x in r]
    r = call("search_faqs", "P001", "parent", query="refund")["data"]["results"]
    assert [x["faq_id"] for x in r] == ["F018"]


def test_faq_no_match_is_empty_and_empty_query_invalid(call):
    assert call("search_faqs", "P001", "parent", query="quantum chromodynamics")["data"]["results"] == []
    assert call("search_faqs", "P001", "parent", query="  ")["error"]["code"] == "invalid_request"
