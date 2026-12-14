"""Polite, resumable, incremental ingestion of a help center via its sitemap."""
import asyncio
import base64
import hashlib
import json
import xml.etree.ElementTree as ET
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup

from . import config, db, llm
from .embed import embed
from .retrieve import index

JOB: dict = {"running": False, "started": None, "finished": None, "report": None, "progress": {}, "error": None}
HEADS = {"h1", "h2", "h3", "h4"}


# ---------- sitemap + planning (pure, unit-tested) ----------
def parse_sitemap(xml_text: str) -> tuple[list[tuple[str, str | None]], list[str]]:
    """Returns (page entries [(url, lastmod)], child sitemap urls)."""
    root = ET.fromstring(xml_text)
    pages, children = [], []
    for el in root:
        tag = el.tag.split("}")[-1]
        loc = lastmod = None
        for c in el:
            t = c.tag.split("}")[-1]
            if t == "loc":
                loc = (c.text or "").strip()
            elif t == "lastmod":
                lastmod = (c.text or "").strip()
        if not loc or not loc.startswith(("http://", "https://")):
            continue
        (children if tag == "sitemap" else pages).append((loc, lastmod) if tag != "sitemap" else loc)
    return pages, children


def plan(entries: list[tuple[str, str | None]], existing: dict[str, dict]) -> dict[str, list]:
    seen: dict[str, str | None] = {}
    for u, lm in entries:
        seen.setdefault(u.split("#")[0], lm)  # dedupe
    p = {"new": [], "changed": [], "unchanged": [], "removed": [], "retry": [], "check": []}
    for u, lm in seen.items():
        row = existing.get(u)
        if row is None:
            p["new"].append(u)
        elif not row["active"]:
            p["new"].append(u)  # came back
        elif row["status"] in ("pending", "failed") and row["attempts"] < config.MAX_ATTEMPTS:
            p["retry"].append(u)
        elif lm is None:
            p["check"].append(u)  # no lastmod: fetch and compare content hash
        elif lm != row["lastmod"]:
            p["changed"].append(u)
        else:
            p["unchanged"].append(u)
    for u, row in existing.items():
        if row["active"] and u not in seen:
            p["removed"].append(u)
    return p


# ---------- parsing + chunking ----------
def parse_article(html: str, url: str) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    for t in soup(["script", "style", "nav", "footer", "header", "aside", "form", "noscript"]):
        t.decompose()
    root = soup.select_one("article") or soup.select_one("main") or soup.select_one("#content") or soup.body or soup
    h1 = root.find("h1") or soup.find("title")
    title = h1.get_text(" ", strip=True) if h1 else url
    sections = [{"heading": title, "parts": [], "images": []}]
    last = ""
    for el in root.find_all(["h1", "h2", "h3", "h4", "p", "li", "pre", "tr", "img"]):
        if el.name in HEADS:
            txt = el.get_text(" ", strip=True)
            if el is h1 or not txt:
                continue
            sections.append({"heading": txt, "parts": [], "images": []})
        elif el.name == "img":
            src = el.get("data-src") or el.get("src")
            if src and not src.startswith("data:"):
                sections[-1]["images"].append({"url": urljoin(url, src), "alt": el.get("alt", ""), "context": last})
        else:
            if el.name == "p" and el.parent and el.parent.name == "li":
                continue
            if el.name == "tr":
                txt = " | ".join(c.get_text(" ", strip=True) for c in el.find_all(["th", "td"]))
            else:
                txt = el.get_text(" ", strip=True)
                if el.name == "li":
                    txt = "- " + txt
            if txt:
                sections[-1]["parts"].append(txt)
                last = txt[:200]
    sections = [s for s in sections if s["parts"] or s["images"]]
    return {"url": url, "title": title, "sections": sections}


def chunk_section(parts: list[str], max_chars: int = 1200, overlap_parts: int = 1) -> list[str]:
    """Split on paragraph/list boundaries, small overlap; never splits a single part."""
    chunks, cur = [], []
    for p in parts:
        if cur and sum(len(x) for x in cur) + len(p) > max_chars:
            chunks.append("\n".join(cur))
            cur = cur[-overlap_parts:] if overlap_parts else []
        cur.append(p)
    if cur:
        chunks.append("\n".join(cur))
    return chunks


def content_hash(article: dict) -> str:
    return hashlib.sha256(json.dumps(article["sections"], sort_keys=True).encode()).hexdigest()


# ---------- storage ----------
def store_article(article: dict, descriptions: dict[str, str], lastmod: str | None, chash: str) -> int:
    """Idempotent: replaces every chunk of this URL inside one transaction."""
    url, title = article["url"], article["title"]
    rows = []
    for s in article["sections"]:
        for ch in chunk_section(s["parts"]):
            rows.append((s["heading"], ch, "text", None))
        for im in s["images"]:
            d = descriptions.get(im["url"]) or im["alt"]
            if d:
                rows.append((s["heading"], f'[Screenshot] {d} (shown near: {im.get("context", "")})', "image", im["url"]))
    with db.tx() as c:
        c.execute("DELETE FROM chunks WHERE url=? AND kind!='expert'", (url,))
        for heading, text, kind, img in rows:
            vec = embed(f"{title} {heading} {text}").tobytes()
            c.execute("INSERT INTO chunks(url,title,heading,text,kind,image_url,vec) VALUES(?,?,?,?,?,?,?)",
                      (url, title, heading, text, kind, img, vec))
        c.execute("""INSERT INTO pages(url,lastmod,content_hash,title,status,attempts,error,active,updated_at)
                     VALUES(?,?,?,?, 'done',0,NULL,1,?)
                     ON CONFLICT(url) DO UPDATE SET lastmod=excluded.lastmod, content_hash=excluded.content_hash,
                     title=excluded.title, status='done', attempts=0, error=NULL, active=1, updated_at=excluded.updated_at""",
                  (url, lastmod, chash, title, db.now()))
    index.invalidate()
    return len(rows)


def deactivate(url: str) -> None:
    with db.tx() as c:
        c.execute("UPDATE chunks SET active=0 WHERE url=?", (url,))
        c.execute("UPDATE pages SET active=0, updated_at=? WHERE url=?", (db.now(), url))
    index.invalidate()


# ---------- network ----------
class Fetcher:
    def __init__(self, client: httpx.AsyncClient):
        self.c = client
        self.robots: dict[str, RobotFileParser | None] = {}

    async def allowed(self, url: str) -> bool:
        host = "{0.scheme}://{0.netloc}".format(urlparse(url))
        if host not in self.robots:
            rp = RobotFileParser()
            try:
                r = await self.c.get(host + "/robots.txt")
                rp.parse(r.text.splitlines() if r.status_code == 200 else [])
            except Exception:
                rp.parse([])
            self.robots[host] = rp
        return self.robots[host].can_fetch(config.USER_AGENT, url)

    async def get(self, url: str, binary: bool = False):
        """Retries 429/5xx/network errors with exponential backoff. 4xx (except 429) is permanent."""
        last = None
        for attempt in range(4):
            try:
                r = await self.c.get(url)
                if r.status_code == 200:
                    return r.content if binary else r.text
                if r.status_code in (429, 500, 502, 503, 504):
                    last = f"HTTP {r.status_code}"
                else:
                    raise PermanentError(f"HTTP {r.status_code}")
            except PermanentError:
                raise
            except Exception as e:  # network/timeouts
                last = repr(e)
            await asyncio.sleep(min(2 ** attempt, 20))
        raise RuntimeError(last or "unknown error")


class PermanentError(Exception):
    pass


async def describe_image(f: Fetcher, url: str) -> str | None:
    row = db.q("SELECT description FROM image_cache WHERE url=?", (url,))
    if row:
        return row[0]["description"]
    if config.MOCK:
        return None
    try:
        if not await f.allowed(url):
            return None
        data = await f.get(url, binary=True)
        if len(data) > 4_500_000 or len(data) < 1500:  # skip huge files and tiny icons
            return None
        mt = "image/png" if data[:4] == b"\x89PNG" else "image/jpeg" if data[:2] == b"\xff\xd8" else "image/webp" if data[8:12] == b"WEBP" else "image/gif" if data[:3] == b"GIF" else None
        if not mt:
            return None
        text = await llm.complete(
            "You describe help-center screenshots for a search index. List visible UI labels, buttons, settings, values and the "
            "step the screenshot illustrates, in <=80 words. If text is unreadable say 'unclear' - never invent labels.",
            "Describe this screenshot.", tier="fast", max_tokens=300, images=[(mt, base64.b64encode(data).decode())])
        db.run("INSERT OR REPLACE INTO image_cache(url,description) VALUES(?,?)", (url, text.strip()))
        return text.strip()
    except Exception:
        return None


async def process_page(f: Fetcher, url: str, lastmod: str | None, counts: dict) -> None:
    row = db.q("SELECT * FROM pages WHERE url=?", (url,))
    prev = dict(row[0]) if row else None
    try:
        if not await f.allowed(url):
            raise PermanentError("blocked by robots.txt")
        html = await f.get(url)
        art = parse_article(html, url)
        h = content_hash(art)
        if prev and prev["content_hash"] == h and prev["status"] == "done" and prev["active"]:
            db.run("UPDATE pages SET lastmod=?, updated_at=? WHERE url=?", (lastmod, db.now(), url))
            counts["unchanged"] += 1
            return
        descs = {}
        imgs = [im for s in art["sections"] for im in s["images"]][: config.MAX_IMAGES_PER_ARTICLE]
        for im in imgs:
            d = await describe_image(f, im["url"])
            if d:
                descs[im["url"]] = d
        store_article(art, descs, lastmod, h)
        counts["updated" if prev and prev["content_hash"] else "added"] += 1
    except Exception as e:
        perm = isinstance(e, PermanentError)
        attempts = config.MAX_ATTEMPTS if perm else (prev["attempts"] if prev else 0) + 1
        db.run("""INSERT INTO pages(url,lastmod,status,attempts,error,active,updated_at) VALUES(?,?, 'failed',?,?,1,?)
                  ON CONFLICT(url) DO UPDATE SET status='failed', attempts=?, error=?, updated_at=?""",
               (url, lastmod, attempts, str(e)[:300], db.now(), attempts, str(e)[:300], db.now()))
        counts["failed"] += 1


async def fetch_sitemap(f: Fetcher, url: str, depth: int = 0) -> list[tuple[str, str | None]]:
    pages, children = parse_sitemap(await f.get(url))
    if depth < 2:
        for ch in children:
            pages += await fetch_sitemap(f, ch, depth + 1)
    return pages


async def run_ingestion(limit: int | None = None) -> dict:
    if JOB["running"]:
        return {"error": "already running"}
    JOB.update(running=True, started=db.now(), finished=None, error=None, report=None)
    counts = {"added": 0, "updated": 0, "unchanged": 0, "removed": 0, "failed": 0}
    try:
        async with httpx.AsyncClient(headers={"User-Agent": config.USER_AGENT}, timeout=30, follow_redirects=True) as c:
            f = Fetcher(c)
            entries = await fetch_sitemap(f, config.SITEMAP_URL)
            existing = {r["url"]: dict(r) for r in db.q("SELECT * FROM pages")}
            pl = plan(entries, existing)
            lm = {u.split("#")[0]: m for u, m in entries}
            for u in pl["removed"]:
                deactivate(u)
                counts["removed"] += 1
            for u in pl["new"]:  # checkpoint: record every discovered URL before fetching
                db.run("INSERT OR IGNORE INTO pages(url,lastmod,status,updated_at) VALUES(?,?, 'pending',?)", (u, lm.get(u), db.now()))
            todo = pl["new"] + pl["changed"] + pl["retry"] + pl["check"]
            counts["unchanged"] += len(pl["unchanged"])
            if limit:
                todo = todo[:limit]
            sem = asyncio.Semaphore(config.CONCURRENCY)
            done = 0

            async def work(u: str):
                nonlocal done
                async with sem:
                    await process_page(f, u, lm.get(u), counts)
                    done += 1
                    JOB["progress"] = {"done": done, "total": len(todo), **counts}
                    await asyncio.sleep(config.DELAY)

            await asyncio.gather(*(work(u) for u in todo))
        report = {"sitemap_urls": len(entries), "planned": {k: len(v) for k, v in pl.items()}, **counts}
        JOB["report"] = report
        db.run("INSERT INTO ingest_reports(started,finished,report) VALUES(?,?,?)", (JOB["started"], db.now(), json.dumps(report)))
        return report
    except Exception as e:
        JOB["error"] = str(e)
        return {"error": str(e)}
    finally:
        JOB.update(running=False, finished=db.now())


def load_samples(path) -> int:
    """Load bundled demo articles (offline) through the same storage path."""
    data = json.loads(open(path, encoding="utf-8").read())
    n = 0
    for a in data:
        art = {"url": a["url"], "title": a["title"], "sections": [
            {"heading": s["heading"], "parts": s["parts"], "images": s.get("images", [])} for s in a["sections"]]}
        descs = {im["url"]: im["description"] for s in a["sections"] for im in s.get("images", []) if "description" in im}
        n += store_article(art, descs, a.get("lastmod"), content_hash(art))
    return n
