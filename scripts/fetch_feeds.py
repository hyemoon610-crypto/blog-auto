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

DEFAULT_CATEGORIES = [
    c.strip()
    for c in os.getenv("FEED_CATEGORIES", "lifestyle,tax,economy,affiliate").split(",")
    if c.strip()
]
DEDUP_DAYS = int(os.getenv("DEDUP_DAYS", "7"))
SIMILARITY_THRESHOLD = float(os.getenv("SIMILARITY_THRESHOLD", "0.45"))

STOPWORDS = {
    "오늘", "내일", "이번주", "최신", "뉴스", "속보", "정보", "방법", "정리",
    "총정리", "가이드", "꿀팁", "이유", "전망", "공개", "발표", "관련", "대한",
    "위해", "생활", "블로그", "추천", "확인", "주의", "완벽", "핵심",
}

DATA_AVAILABILITY_NOTE = "검색량/순위상승폭: 조회 불가 (외부 API 미제공)"


def estimate_monetization(title: str, category: str) -> dict[str, str]:
    text = f"{title} {category}".lower()
    if any(
        k in text
        for k in ["연말정산", "isa", "세액공제", "연금", "최저시급", "중위소득", "원천징수", "세금", "환급"]
    ):
        return {
            "monetization": "상(애드포스트·금융제휴)",
            "monetization_fit": "고단가 금융·세금",
            "competition": "중~상",
            "seasonality": "1~2월 피크",
        }
    if any(k in text for k in ["난방", "가전", "온수", "가습기", "할인", "추천", "제휴", "ai"]):
        return {
            "monetization": "상(제휴마케팅)",
            "monetization_fit": "제휴·가전",
            "competition": "상",
            "seasonality": "겨울철",
        }
    return {
        "monetization": "중(이슈·정보성)",
        "monetization_fit": "이슈 트래픽",
        "competition": "중",
        "seasonality": "단기~상시",
    }


def load_feeds() -> list[tuple[str, str]]:
    if not FEEDS_PATH.exists():
        return []
    feeds: list[tuple[str, str]] = []
    for raw in FEEDS_PATH.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "|" not in line:
            continue
        cat, url = line.split("|", 1)
        cat = cat.strip()
        url = url.strip()
        if DEFAULT_CATEGORIES and cat not in DEFAULT_CATEGORIES:
            continue
        feeds.append((cat, url))
    return feeds


def load_history() -> list[dict]:
    if not HISTORY_PATH.exists():
        return []
    try:
        data = json.loads(HISTORY_PATH.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return data
        if isinstance(data, dict) and isinstance(data.get("entries"), list):
            return data["entries"]
    except Exception:
        return []
    return []


def tokenize(text: str) -> set[str]:
    cleaned = re.sub(r"[^0-9가-힣a-zA-Z\s]", " ", text.lower())
    tokens = {
        tok for tok in cleaned.split()
        if len(tok) >= 2 and tok not in STOPWORDS
    }
    return tokens


def jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def parse_pub_date(raw_date: str, now_utc: dt.datetime) -> tuple[str, str]:
    if not raw_date:
        return now_utc.isoformat(), "7d"
    try:
        parsed = email.utils.parsedate_to_datetime(raw_date)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        parsed_utc = parsed.astimezone(dt.timezone.utc)
        diff = now_utc - parsed_utc
        window_tag = "24h" if diff.total_seconds() <= 86400 else "7d"
        return parsed_utc.isoformat(), window_tag
    except Exception:
        return raw_date, "7d"


def fetch_rss(category: str, url: str, now_utc: dt.datetime) -> list[dict]:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; BlogPipeline/1.0)"},
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            xml_bytes = resp.read()
    except Exception as exc:
        return [{
            "category": category,
            "error": str(exc),
            "url": url,
        }]

    root = ET.fromstring(xml_bytes)
    items: list[dict] = []
    for node in root.findall(".//item"):
        title = (node.findtext("title") or "").strip()
        link = (node.findtext("link") or "").strip()
        pub_raw = (node.findtext("pubDate") or "").strip()
        source = (node.findtext("source") or "GoogleNews").strip()
        if not title:
            continue

        published_iso, window_tag = parse_pub_date(pub_raw, now_utc)
        estimate = estimate_monetization(title, category)
        keywords = sorted(tokenize(title))[:6]

        items.append({
            "category": category,
            "source": source,
            "title": title,
            "link": link,
            "published_at": published_iso,
            "window_tag": window_tag,
            "keywords": keywords,
            "data_availability": DATA_AVAILABILITY_NOTE,
            **estimate,
        })
    return items


def is_duplicate(item: dict, history: list[dict], cutoff_date: dt.date) -> tuple[bool, str]:
    item_tokens = tokenize(item["title"])
    item_url = (item.get("link") or "").strip()

    for entry in history:
        entry_date_str = str(entry.get("date", ""))[:10]
        try:
            entry_date = dt.date.fromisoformat(entry_date_str)
            if entry_date < cutoff_date:
                continue
        except ValueError:
            pass

        if item_url and entry.get("url") == item_url:
            return True, "exact_url"

        hist_title = str(entry.get("title", ""))
        hist_kw = [str(k) for k in entry.get("keywords", [])]
        hist_tokens = tokenize(hist_title) | {k.lower() for k in hist_kw if len(k) >= 2}

        score = jaccard(item_tokens, hist_tokens)
        if score >= SIMILARITY_THRESHOLD:
            return True, f"similarity:{score:.2f}"
    return False, ""


def main() -> None:
    kst = dt.timezone(dt.timedelta(hours=9))
    now_kst = dt.datetime.now(kst)
    now_utc = now_kst.astimezone(dt.timezone.utc)
    cutoff_date = (now_kst - dt.timedelta(days=DEDUP_DAYS)).date()

    history = load_history()
    feeds = load_feeds()

    raw_items: list[dict] = []
    feed_errors: list[dict] = []

    for cat, url in feeds:
        fetched = fetch_rss(cat, url, now_utc)
        for entry in fetched:
            if "error" in entry:
                feed_errors.append(entry)
            else:
                raw_items.append(entry)

    seen_titles: set[str] = set()
    candidates: list[dict] = []
    skipped: list[dict] = []

    for item in raw_items:
        norm_title = re.sub(r"\s+", " ", item["title"].lower()).strip()
        if norm_title in seen_titles:
            skipped.append({**item, "reason": "batch_duplicate"})
            continue
        seen_titles.add(norm_title)

        dup, reason = is_duplicate(item, history, cutoff_date)
        if dup:
            skipped.append({**item, "reason": reason})
            continue
        candidates.append(item)

    monetization_rank = {"상(애드포스트·금융제휴)": 0, "상(제휴마케팅)": 1, "중(이슈·정보성)": 2}
    window_rank = {"24h": 0, "7d": 1}
    candidates.sort(
        key=lambda x: (
            window_rank.get(x.get("window_tag", "7d"), 9),
            monetization_rank.get(x.get("monetization", ""), 9),
        )
    )

    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "collected_at_kst": now_kst.strftime("%Y-%m-%d %H:%M:%S KST"),
        "categories": DEFAULT_CATEGORIES,
        "dedup_days": DEDUP_DAYS,
        "similarity_threshold": SIMILARITY_THRESHOLD,
        "data_availability": DATA_AVAILABILITY_NOTE,
        "feed_errors": feed_errors,
        "candidates": candidates[:30],
        "skipped": skipped[:50],
    }
    OUT_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved {len(payload['candidates'])} candidates ({len(skipped)} skipped)")


if __name__ == "__main__":
    main()
