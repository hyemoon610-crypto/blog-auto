from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CANDIDATES_PATH = ROOT / "output" / "candidates.json"
GUIDELINES_PATH = ROOT / "config" / "guidelines.md"
OUTPUT_DIR = ROOT / "output"


def load_candidates() -> dict:
    if not CANDIDATES_PATH.exists():
        return {"candidates": [], "collected_at_kst": "미확인"}
    return json.loads(CANDIDATES_PATH.read_text(encoding="utf-8"))


def select_items(items: list[dict], mode: str) -> list[dict]:
    if not items:
        return []
    if mode == "economy":
        filtered = [i for i in items if i.get("category") in {"economy", "tax"}]
        return (filtered or items)[:3]
    if mode in {"topic-today", "topic-tomorrow", "weekly"}:
        return items[:5]
    return items[:1]


def build_brief(data: dict, mode: str, date_str: str) -> str:
    collected_at = data.get("collected_at_kst") or f"{date_str} (KST 미기록)"
    items = select_items(data.get("candidates", []), mode)

    if items:
        lead = items[0]
        lead_title = lead.get("title", "제목 미확인")
        lead_source = lead.get("source", "GoogleNews")
        lead_cat = lead.get("category", "lifestyle")
        keywords = lead.get("keywords") or ["생활정보", "제도", "정리"]
    else:
        lead_title = "신규 후보 없음 (중복 제외 또는 피드 확인 필요)"
        lead_source = "GoogleNews"
        lead_cat = "lifestyle"
        keywords = ["생활정보", "체크리스트"]

    kw_text = ", ".join(keywords[:6])
    short_kw = keywords[0] if keywords else "핵심정보"

    rows = []
    for item in items:
        rows.append(
            f"| {item.get('window_tag', '7d')} "
            f"| {item.get('title', '').replace('|', ' ')} "
            f"| {item.get('monetization', '중(이슈·정보성)')} "
            f"| {item.get('competition', '중')} "
            f"| {item.get('seasonality', '단기~상시')} |"
        )
    table_block = (
        "| 기간 | 후보 이슈 | 수익 모델(AI 추정) | 경쟁도(AI 추정) | 계절성(AI 추정) |\n"
        "| :--- | :--- | :--- | :--- | :--- |\n"
        + ("\n".join(rows) if rows else "| - | 후보 없음 | - | - | - |")
    )

    lines = [
        f"# 블로그 브리프 ({date_str} / mode: {mode})",
        "",
        "## 데이터 수집 기준 및 한계 고지",
        f"- 수집 기준 시각: {collected_at}",
        "- 실제 확인 데이터: Google News RSS로 수집된 기사 제목·출처·발행 시각 기준",
        "- 조회 불가 항목: 네이버 데이터랩·쇼핑 인사이트 실시간 검색량 및 순위 상승폭은 외부 API 미제공으로 '조회 불가' 처리 (임의 생성 금지)",
        "- AI 추정치: 수익 모델·경쟁도·계절성은 키워드/카테고리 규칙 기반 추정 등급",
        "",
        "## 후보별 수익화 요약 (AI 추정)",
        table_block,
        "",
        "## 작성 규칙 요약",
        "- 목적: 최신 트렌드·생활 밀착형 정보 전달, 검색 유입 및 방문자 증가",
        "- 기준: 네이버 블로그, 본문 1,500~2,000자 내외, 자연스럽고 친근한 존댓말",
        "- 문단 구성: 모바일 가독성 중심(짧은 호흡, 불필요한 인사말·반복 설명 제외)",
        "- 키워드/검증: 핵심 키워드 자연 배치, 확인되지 않은 정보·수치 사용 금지",
        "- 필수 출력: 1) 검색 노출용 제목 2) 썸네일 문구 3) 블로그 본문 4) 이미지 추천·삽입 위치 5) 해시태그 15~20개 6) 참고 출처",
        "",
        "## 1. 검색 노출을 고려한 제목",
        f"- 초안: {lead_title} - {lead_source} | 핵심 키워드({kw_text}) 총정리",
        "",
        "## 2. 썸네일 문구",
        f"- 메인: {short_kw} 핵심 정리",
        f"- 서브: {date_str} 기준 체크포인트",
        "",
        "## 3. 블로그 본문 (목표: 1,500~2,000자, 모바일 호흡)",
        f"- 기준 이슈: {lead_title} - {lead_source}",
        "- 작성 지침: 불필요한 인사말 없이 핵심 배경부터 시작하고, 문단당 2~3문장 이내로 구성하세요. 출처로 확인된 수치·사실만 반영하세요.",
        "[본문 초안 작성 영역]",
        "",
        "## 4. 본문에 활용할 이미지 추천 및 삽입 위치",
        "- 도입부 직후: 핵심 요약 카드뉴스/체크리스트 이미지",
        "- 본문 중반(제도·절차 설명 뒤): 비교표 또는 단계별 흐름도",
        "- 마무리 전: 한눈에 보는 요약 배너",
        "",
        "## 5. 관련 해시태그 (15~20개)",
        "#생활정보 #꿀팁 #정보공유 #일상정보 #체크리스트 #모바일정보 #최신정보 #실용정보 #정책정보 #가이드 #정리노트 #현명한소비 #생활가이드 #정보블로그 #오늘의정보 #알아두면좋은정보",
        "",
        "## 6. 참고 출처",
        f"- GoogleNews_{lead_cat} ({date_str})",
    ]

    if GUIDELINES_PATH.exists():
        lines.extend(["", "<!-- guidelines loaded -->"])

    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", default="today")
    args = parser.parse_args()

    kst = dt.timezone(dt.timedelta(hours=9))
    date_str = dt.datetime.now(kst).strftime("%Y-%m-%d")

    data = load_candidates()
    brief = build_brief(data, args.mode, date_str)

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    out_file = OUTPUT_DIR / f"{date_str}-{args.mode}.md"
    out_file.write_text(brief, encoding="utf-8")
    print(f"Wrote {out_file}")


if __name__ == "__main__":
    main()
