from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CANDIDATES_PATH = ROOT / "output" / "candidates.json"
GUIDELINES_PATH = ROOT / "config" / "guidelines.md"
OUT_DIR = ROOT / "output"

VALID_MODES = {"today", "topic-today", "economy", "topic-tomorrow", "weekly"}


def load_candidates() -> list[dict]:
    if not CANDIDATES_PATH.exists():
        return []
    data = json.loads(CANDIDATES_PATH.read_text(encoding="utf-8"))
    return data.get("candidates", [])


def load_guidelines() -> str:
    if GUIDELINES_PATH.exists():
        return GUIDELINES_PATH.read_text(encoding="utf-8").strip()
    return (
        "- 네이버 블로그 기준, 본문 1,500~2,000자 내외\n"
        "- 자연스럽고 친근한 존댓말, 모바일 가독성 중심 문단 분리\n"
        "- 확인되지 않은 정보·수치 사용 금지, 불필요한 인사말·반복 제외"
    )


def pick_candidates(candidates: list[dict], mode: str) -> list[dict]:
    if mode == "economy":
        econ = [c for c in candidates if c.get("category") == "economy"]
        pool = econ if econ else candidates
        return pool[:1]
    if mode == "topic-today":
        return candidates[:5]
    if mode == "topic-tomorrow":
        return candidates[1:4] if len(candidates) > 1 else candidates[:3]
    if mode == "weekly":
        return candidates[:7]
    return candidates[:1]


def render_six_blocks(item: dict, mode: str, today_str: str) -> str:
    title = item.get("title", "후보 주제 없음")
    url = item.get("url", "")
    source = item.get("source", "출처 미상")
    pub_date = item.get("date", today_str)
    keywords = item.get("keywords", [])[:6]
    kw_line = ", ".join(keywords) if keywords else "생활정보"

    source_line = f"- [{source}]({url}) ({pub_date})" if url else f"- {source} ({pub_date})"

    return f"""## 1. 검색 노출을 고려한 제목
- 초안: {title} | 핵심 키워드({kw_line}) 총정리

## 2. 썸네일 문구
- 메인: {keywords[0] if keywords else '생활정보'} 핵심 정리
- 서브: {pub_date} 기준 체크포인트

## 3. 블로그 본문 (목표: 1,500~2,000자, 모바일 호흡)
- 기준 이슈: {title}
- 작성 지침: 불필요한 인사말 없이 핵심 배경부터 시작하고, 문단당 2~3문장 이내로 구성하세요. 출처로 확인된 수치·사실만 반영하세요.

[본문 초안 작성 영역]

## 4. 본문에 활용할 이미지 추천 및 삽입 위치
- 도입부 직후: 핵심 요약 카드뉴스/체크리스트 이미지
- 본문 중반(제도·절차 설명 뒤): 비교표 또는 단계별 흐름도
- 마무리 전: 한눈에 보는 요약 배너

## 5. 관련 해시태그 (15~20개)
#생활정보 #꿀팁 #정보공유 #일상정보 #체크리스트 #모바일정보 #최신정보 #실용정보 #정책정보 #가이드 #정리노트 #현명한소비 #생활가이드 #정보블로그 #오늘의정보 #알아두면좋은정보

## 6. 참고 출처
{source_line}
"""


def build_markdown(mode: str, candidates: list[dict], guidelines: str) -> str:
    today = dt.date.today().isoformat()
    selected = pick_candidates(candidates, mode)

    header = [
        f"# 블로그 브리프 ({today} / mode: {mode})",
        "",
        "## 작성 규칙 요약",
        guidelines,
        "",
    ]

    if not selected:
        header.append("> 수집된 후보가 없습니다. `config/feeds.txt`와 `output/candidates.json`을 확인하세요.")
        return "\n".join(header)

    if mode == "weekly":
        days = ["월", "화", "수", "목", "금", "토", "일"]
        rows = ["## 주간 기획안", "", "| 요일 | 카테고리 | 후보 주제 | 출처 |", "| --- | --- | --- | --- |"]
        for idx, day in enumerate(days):
            if idx < len(selected):
                c = selected[idx]
                rows.append(
                    f"| {day} | {c.get('category', '-')} | {c.get('title', '-')} | {c.get('source', '-')} |"
                )
            else:
                rows.append(f"| {day} | lifestyle | (후보 보충 필요) | - |")
        return "\n".join(header + rows)

    if mode in {"topic-today", "topic-tomorrow"}:
        lines = ["## 추천 주제 후보", ""]
        for i, c in enumerate(selected, start=1):
            kw = ", ".join(c.get("keywords", [])[:5])
            lines.append(f"{i}. **{c.get('title', '')}** ({c.get('source', '')}, {c.get('date', '')}) — 키워드: {kw}")
        return "\n".join(header + lines)

    return "\n".join(header) + "\n" + render_six_blocks(selected[0], mode, today)


def main() -> None:
    mode = os.getenv("MODE", "today").strip()
    if mode not in VALID_MODES:
        mode = "today"

    candidates = load_candidates()
    guidelines = load_guidelines()
    markdown = build_markdown(mode, candidates, guidelines)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    today_str = dt.date.today().isoformat()
    out_file = OUT_DIR / f"{today_str}-{mode}.md"
    out_file.write_text(markdown, encoding="utf-8")
    print(f"Wrote brief -> {out_file}")


if __name__ == "__main__":
    main()
