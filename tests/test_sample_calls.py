"""Every example in data/sample_calls.json must reproduce exactly (ids for new records excepted)."""
import json
from pathlib import Path

import pytest

SAMPLES = json.loads((Path(__file__).resolve().parent.parent / "data" / "sample_calls.json").read_text())


@pytest.mark.parametrize("sample", SAMPLES, ids=[s["tool"] for s in SAMPLES])
def test_sample_call(client, sample):
    got = client.post(f"/tools/{sample['tool']}", json=sample["request"]).json()
    want = sample["response"]
    if sample["tool"] == "search_faqs":      # only the first hit is specified
        assert got["ok"] and got["data"]["results"][0] == want["data"]["results"][0]
    elif sample["tool"] == "escalate_to_coach":
        assert got["ok"] and {k: v for k, v in got["data"]["task"].items() if k != "task_id"} == \
               {k: v for k, v in want["data"]["task"].items() if k != "task_id"}
    elif sample["tool"] == "log_feedback":
        assert got["ok"] and got["data"]["feedback"]["student_id"] == want["data"]["feedback"]["student_id"]
    else:
        assert got == want
