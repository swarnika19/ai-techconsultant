import os, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["KB_DB"] = os.path.join(tempfile.mkdtemp(), "t.sqlite")
os.environ["MOCK_LLM"] = "1"
os.environ["DAILY_INGEST"] = "0"
from fastapi.testclient import TestClient
from kb import ingest, db
from kb.main import app

SITEMAP = """<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://x.io/a</loc><lastmod>2026-01-01</lastmod></url>
<url><loc>https://x.io/a</loc></url><url><loc>ftp://bad</loc></url><url><loc>https://x.io/b</loc><lastmod>2026-02-01</lastmod></url></urlset>"""


def test_sitemap_parse_validates():
    pages, ch = ingest.parse_sitemap(SITEMAP)
    assert [p[0] for p in pages] == ["https://x.io/a", "https://x.io/a", "https://x.io/b"] and ch == []


def test_plan_detects_new_changed_removed():
    entries = [("https://x.io/a", "2026-01-01"), ("https://x.io/a", None), ("https://x.io/b", "2026-03-01"), ("https://x.io/n", "1")]
    ex = {"https://x.io/a": dict(lastmod="2026-01-01", status="done", attempts=0, active=1),
          "https://x.io/b": dict(lastmod="2026-02-01", status="done", attempts=0, active=1),
          "https://x.io/gone": dict(lastmod="x", status="done", attempts=0, active=1)}
    p = ingest.plan(entries, ex)
    assert p["new"] == ["https://x.io/n"] and p["changed"] == ["https://x.io/b"]
    assert p["unchanged"] == ["https://x.io/a"] and p["removed"] == ["https://x.io/gone"]


def test_parser_keeps_image_context_and_drops_nav():
    html = "<nav>MENU</nav><article><h1>T</h1><h2>Step</h2><p>Click Save.</p><img src='/s.png' alt='save'><ul><li>one</li></ul></article>"
    a = ingest.parse_article(html, "https://x.io/p")
    assert "MENU" not in str(a) and a["sections"][0]["images"][0]["url"] == "https://x.io/s.png"
    assert a["sections"][0]["images"][0]["context"] == "Click Save."


def test_chunking_and_idempotent_store():
    assert len(ingest.chunk_section(["x" * 700, "y" * 700, "z" * 700])) == 3
    art = {"url": "u://1", "title": "T", "sections": [{"heading": "H", "parts": ["hello world"], "images": []}]}
    ingest.store_article(art, {}, "1", "h"); ingest.store_article(art, {}, "1", "h")
    assert db.q("SELECT COUNT(*) c FROM chunks WHERE url='u://1'")[0]["c"] == 1
    ingest.deactivate("u://1")
    assert db.q("SELECT COUNT(*) c FROM chunks WHERE url='u://1' AND active=1")[0]["c"] == 0


def test_api_answer_abstain_and_expert_loop():
    ingest.load_samples(os.path.join(os.path.dirname(__file__), '..', 'data', 'samples.json'))
    with TestClient(app) as c:
        r = c.post("/query", json={"question": "How do I refund a payment?"}).json()
        assert r["status"] == "answered" and r["sources"][0]["url"] == "sample://billing/refunds"
        r = c.post("/query", json={"question": "what is the airspeed of a swallow"}).json()
        assert r["status"] == "insufficient_evidence" and r["escalation_id"]
        eid = r["escalation_id"]
        c.post(f"/escalations/{eid}/resolve", json={"answer": "African or European swallow? Ask support.", "publish": False})
        assert c.post("/query", json={"question": "airspeed swallow", "escalate": False}).json()["status"] == "insufficient_evidence"
        c.post(f"/escalations/{eid}/approve")
        assert c.post("/query", json={"question": "what is the airspeed of a swallow", "escalate": False}).json()["status"] == "answered"
        assert c.post("/query", json={"question": "x"}).status_code == 422
