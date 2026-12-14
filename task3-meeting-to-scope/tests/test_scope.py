import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["SCOPE_DATA"] = tempfile.mkdtemp()
os.environ["MOCK_LLM"] = "1"
from fastapi.testclient import TestClient
from scope.main import app
from scope.pipeline import chunk_transcript

T = os.path.join(os.path.dirname(__file__), "..", "transcripts")
A, C = (open(os.path.join(T, f), encoding="utf-8").read() for f in ("meeting_a_website.txt", "meeting_c_followup.txt"))


def test_chunking_overlaps_and_numbers():
    ch = chunk_transcript("\n".join(f"line {i} " + "x" * 50 for i in range(200)), max_chars=1000, overlap=3)
    assert len(ch) > 3 and ch[0].startswith("[L1]")


def test_full_flow_gate_and_diff():
    c = TestClient(app)
    p = c.post("/projects", json={"name": "Sunrise"}).json()
    v1 = c.post(f"/projects/{p['id']}/meetings", json={"text": A}).json()
    assert len(v1["requirements"]) >= 4 and v1["estimate"]["likely"] > 0 and v1["change_report"] is None
    assert c.post(f"/projects/{p['id']}/versions/1/send").status_code == 403          # unapproved -> blocked
    assert c.post(f"/projects/{p['id']}/meetings", json={"text": C}).status_code == 409  # no approved baseline yet
    assert c.post(f"/projects/{p['id']}/versions/1/approve", json={"reviewer": "Priya"}).status_code == 200
    v2 = c.post(f"/projects/{p['id']}/meetings", json={"text": C}).json()
    ch = v2["change_report"]["changes"]
    assert ch["removed"] and ch["added"] and v2["change_report"]["constraint_changes"]["deadline"]["after"]
    assert v2["status"] == "draft" and c.post(f"/projects/{p['id']}/versions/2/send").status_code == 403
    c.post(f"/projects/{p['id']}/versions/2/approve", json={"reviewer": "Priya"})
    assert c.post(f"/projects/{p['id']}/versions/2/send").json()["status"].startswith("sent")
