from __future__ import annotations

import datetime as dt
import email.utils
import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FEEDS_PATH = ROOT / "config" / "feeds.txt"
HISTORY_PATH = ROOT / "state" / "history.json"
OUT_PATH = ROOT / "output" / "candidates.json"

DEFAULT_CATEGORIES = {
    c.strip()
    for c in os.getenv("FEED_CATEGORIES", "lifestyle").split(",")
    if c.strip()
}
DEDUP_DAYS = int(os.getenv("DEDUP_DAYS", "7"))
SIMILARITY_THRESHOLD = float(os.getenv("SIMILARITY_THRESHOLD", "0.45"))

STOPWORDS = {
    "오늘", "내일", "이번주", "최신", "뉴스", "속보", "정보", "방법", "정리",
    "총정리", "가이드", "꿀팁", "이유", "전망", "공개", "발표", "관련", "대한",
    "위해", "생활", "블로그", "추천", "확인", "주의", "완벽", "핵심",
}


def extract_keywords(title: str) -> set[str]:
    cleaned = re.sub(r"[^\w가-힣\s]", " ", title.lower())
    tokens = {
        tok.strip()
        for tok in cleaned.split()
        if len(tok.strip()) >= 2 and tok.strip() not in STOPWORDS
    }
    return tokens


def parse_pub_date(raw: str | None) -> dt.date:
    if not raw:
        return dt.date.today()
    try:
        return email.utils.parsedate_to_datetime(raw).date()
    except Exception:
        pass
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", raw)
    if m:
        return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return dt.date.today()


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def is_duplicate(
    pub_date: dt.date,
    keywords: set[str],
    history_entries: list[dict],
) -> tuple[bool, str | None]:
    for item in history_entries:
        try:
            hist_date = dt.date.fromisoformat(item["date"])
        except Exception:
            continue
        day_diff = abs((pub_date - hist_date).days)
        if day_diff > DEDUP_DAYS:
            continue

        hist_kw = set(item.get("keywords", []))
        overlap = keywords & hist_kw
        score = jaccard(keywords, hist_kw)

        if score >= SIMILARITY_THRESHOLD or len(overlap) >= 2:
            reason = (
                f"date_diff={day_diff}d, sim={score:.2f}, "
                f"overlap={sorted(overlap)}, ref={item.get('title', '')}"
            )
            return True, reason
    return False, None


def load_feeds() -> list[tuple[str, str, str]]:
    feeds: list[tuple[str, str, str]] = []
    for line in FEEDS_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("|", 2)]
        if len(parts) != 3:
            continue
        cat, name, url = parts
        if cat in DEFAULT_CATEGORIES:
            feeds.append((cat, name, url))
    return feeds


def fetch_rss(url: str, timeout: int = 15) -> list[dict]:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; BlogBriefBot/1.0)"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        xml_bytes = resp.read()

    root = ET.fromstring(xml_bytes)
    items: list[dict] = []

    for elem in root.findall(".//item") or root.findall(".//{http://www.w3.org/2005/Atom}entry"):
        title = (
            elem.findtext("title")
            or elem.findtext("{http://www.w3.org/2005/Atom}title")
            or ""
        ).strip()
        link = (
            elem.findtext("link")
            or (
                elem.find("{http://www.w3.org/2005/Atom}link").attrib.get("href", "")
                if elem.find("{http://www.w3.org/2005/Atom}link") is not None
                else ""
            )
        ).strip()
        pub_raw = (
            elem.findtext("pubDate")
            or elem.findtext("updated")
            or elem.findtext("{http://www.w3.org/2005/Atom}updated")
        )
        if title:
            items.append({
                "title": title,
                "url": link,
                "date": parse_pub_date(pub_raw).isoformat(),
            })
    return items


def main() -> None:
    history = json.loads(HISTORY_PATH.read_text(encoding="utf-8")) if HISTORY_PATH.exists() else {"entries": []}
    entries = history.get("entries", [])

    candidates: list[dict] = []
    skipped: list[dict] = []

    for cat, source_name, url in load_feeds():
        try:
            items = fetch_rss(url)
        except Exception as exc:
            skipped.append({"source": source_name, "error": str(exc)})
            continue

        for it in items:
            pub_date = dt.date.fromisoformat(it["date"])
            kw = extract_keywords(it["title"])
            dup, reason = is_duplicate(pub_date, kw, entries)
            record = {
                "category": cat,
                "source": source_name,
                "date": it["date"],
                "title": it["title"],
                "url": it["url"],
                "keywords": sorted(kw),
            }
            if dup:
                record["duplicate_reason"] = reason
                skipped.append(record)
            else:
                candidates.append(record)

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
        "categories": sorted(DEFAULT_CATEGORIES),
        "dedup_days": DEDUP_DAYS,
        "similarity_threshold": SIMILARITY_THRESHOLD,
        "candidate_count": len(candidates),
        "candidates": candidates,
        "skipped_count": len(skipped),
        "skipped": skipped,
    }
    OUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved {len(candidates)} candidates, skipped {len(skipped)} -> {OUT_PATH}")


if __name__ == "__main__":
    main()
