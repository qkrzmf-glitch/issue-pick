from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import json
import os
import re
import sqlite3
import threading
import urllib.parse
from bs4 import BeautifulSoup
from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
import requests
import uvicorn

app = FastAPI()
DB_PATH = "issues.db"

CATEGORIES = {
    "경제": "101",
    "정치": "100",
    "사회": "102",
    "IT/과학": "105",
    "생활/문화": "103",
    "세계": "104",
}

CATEGORY_FALLBACK_IMAGES = {
    "경제": (
        "https://images.unsplash.com/photo-1611974789855-9c2a0a7236a3?auto=format&fit=crop&w=800&q=80"
    ),
    "정치": (
        "https://images.unsplash.com/photo-1541872703-74c5e44368f9?auto=format&fit=crop&w=800&q=80"
    ),
    "사회": (
        "https://images.unsplash.com/photo-1517048676732-d65bc937f952?auto=format&fit=crop&w=800&q=80"
    ),
    "생활/문화": (
        "https://images.unsplash.com/photo-1513694203232-719a280e022f?auto=format&fit=crop&w=800&q=80"
    ),
    "세계": (
        "https://images.unsplash.com/photo-1526778548025-fa2f459cd5c1?auto=format&fit=crop&w=800&q=80"
    ),
    "IT/과학": (
        "https://images.unsplash.com/photo-1518770660439-4636190af475?auto=format&fit=crop&w=800&q=80"
    ),
}

# ★ 기사에 등장하는 전문 용어 정밀 사전 (즉시 매칭되어 로딩 지연 제로!)
CORE_TERM_DICT = {
    "세액공제": (
        "산출된 세금에서 일정 금액을 직접 깎아주는 제도로, 기업의 설비 투자나"
        " 국내 생산을 유도하는 핵심 세제 혜택."
    ),
    "단체교섭": (
        "노동조합이 사용자(회사)와 임금, 근로시간, 복지 등 근로조건에 관해"
        " 협상하고 합의하는 법적 절차."
    ),
    "잠정합의안": (
        "노사 대표단이 교섭 끝에 일차적으로 도출한 합의안으로, 조합원 찬반"
        " 투표를 통과해야 최종 확정됨."
    ),
    "파업": (
        "노동자들이 근로조건 개선이나 요구사항 관철을 위해 집단적으로 업무를"
        " 중단하는 쟁의행위."
    ),
    "기준금리": (
        "한국은행이 금융기관과 거래할 때 기준이 되는 정책 금리로, 시중 예금·대출"
        " 금리의 뿌리가 됨."
    ),
    "환율": (
        "자국 화폐(원화)와 외국 화폐(달러 등)의 교환 비율로, 수출입 기업의"
        " 채산성과 수입 물가에 직결됨."
    ),
    "인플레이션": (
        "통화량 팽창이나 원자재 가격 상승 등으로 화폐 가치가 떨어지고 전반적인"
        " 물가가 지속적으로 오르는 현상."
    ),
    "IRA": (
        "미국의 '인플레이션 감축법'으로, 자국 및 우방국에서 생산·조립된"
        " 전기차·배터리에만 보조금과 세액공제를 주는 법안."
    ),
    "보조금": (
        "정부가 특정 산업 육성이나 물가 안정, 친환경 보급 등을 목적으로 기업이나"
        " 소비자에게 지원하는 자금."
    ),
    "관세": (
        "국가 간 무역에서 국경을 통과하는 수입 물품에 부과하는 세금으로, 자국"
        " 산업 보호 수단으로 활용됨."
    ),
    "무역수지": (
        "일정 기간 한 나라의 상품 수출액에서 수입액을 뺀 차액으로, 수출이 많으면"
        " 흑자, 수입이 많으면 적자라고 함."
    ),
    "HBM": (
        "고대역폭메모리(High Bandwidth Memory)로, 여러 개의 D램을 수직으로 쌓아"
        " AI 데이터 처리 속도를 극대화한 차세대 반도체."
    ),
    "파운드리": (
        "반도체 설계 전문 기업으로부터 도면을 받아 생산만 전담하는 반도체 위탁"
        " 제조 산업."
    ),
    "온디바이스": (
        "외부 클라우드 서버를 거치지 않고 스마트폰·PC 등 기기 자체 칩셋에서"
        " AI 연산을 직접 처리하는 기술."
    ),
    "DSR": (
        "총부채원리금상환비율로, 대출자의 연간 소득 대비 모든 대출의 원금과"
        " 이자 상환액이 차지하는 비율."
    ),
    "전세대출": (
        "주택 임차인이 전세 보증금을 마련하기 위해 은행 및 보증기관의 보증을"
        " 통해 빌리는 주택금융 자금."
    ),
    "공매도": (
        "주가가 하락할 것을 예상하고 주식을 빌려서 먼저 판 뒤, 나중에 싼값에"
        " 사서 갚아 차익을 얻는 투자 기법."
    ),
    "상법": (
        "기업의 지배구조, 주주 권리, 이사의 충실 의무 등 상거래와 회사 운영의"
        " 기본 원칙을 규정한 법률."
    ),
    "본회의": (
        "국회의원 전원으로 구성되어 상임위원회를 통과한 법률안이나 예산안을"
        " 최종 심의·표결하는 최고 의결 회의."
    ),
    "추경": (
        "추가경정예산의 줄임말로, 이미 확정된 본예산에 경기 침체나 재난 등"
        " 부득이한 사유가 생겼을 때 추가로 편성하는 예산."
    ),
    "특검": (
        "특별검사의 줄임말로, 고위 공직자 비리나 정치적 중대 사건을 기존 검찰과"
        " 독립하여 수사하도록 임명된 검사."
    ),
    "탄핵": (
        "일반 사법 절차로 처벌하기 어려운 고위 공직자나 법관이 중대한 위법을"
        " 저질렀을 때 국회가 파면을 소추하는 제도."
    ),
    "구속영장": (
        "범죄 혐의가 중대하고 증거인멸이나 도주 우려가 있는 피의자를 강제로"
        " 구금하기 위해 법원이 발부하는 명령서."
    ),
    "기소": (
        "검사가 범죄 혐의가 있다고 판단되는 피의자에 대해 법원에 정식 재판을"
        " 청구하는 절차."
    ),
    "의대증원": (
        "필수의료 및 지역의료 인력 부족을 해결하기 위해 의과대학 신입생"
        " 모집 정원을 늘리는 정부 보건의료 정책."
    ),
    "국민연금": (
        "국민이 소득 활동을 할 때 보험료를 납부했다가 노령·장애·사망 시 연금을"
        " 지급받아 기본 생활을 유지하는 사회보험."
    ),
    "점유율": (
        "전체 시장의 총판매량이나 매출액 중에서 특정 기업이나 브랜드의 제품이"
        " 차지하는 비율."
    ),
    "내수": (
        "수출과 반대되는 개념으로, 국내에서 생산된 상품이나 서비스가 국내"
        " 시장에서 소비되는 수요."
    ),
}

PC_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        " (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
    )
}


def init_db():
  conn = sqlite3.connect(DB_PATH)
  cur = conn.cursor()
  cur.execute("""
        CREATE TABLE IF NOT EXISTS news_issues_v3 (
            id TEXT PRIMARY KEY,
            period_type TEXT,
            category TEXT,
            title TEXT,
            summary TEXT,
            bg TEXT,
            terms TEXT,
            img_url TEXT,
            mentions INTEGER,
            created_at DATE
        )
    """)
  conn.commit()
  conn.close()


def clean_sentence(s: str) -> str:
  s = re.sub(
      r"\[.*?\]|\(.*?제공.*?\)|\(.*?AI\s*생성.*?\)|【.*?】|◆|▲|■|▷|▶", "", s
  )
  s = re.sub(r"[가-힣]{2,4}\s*(기자|특파원)\s*=?", "", s)
  return s.strip()


def fetch_article_full(article_url: str, fallback_lede: str):
  if not article_url:
    return [clean_sentence(fallback_lede)], ""
  try:
    resp = requests.get(article_url, headers=PC_HEADERS, timeout=3.5)
    soup = BeautifulSoup(resp.text, "html.parser")

    og_img = soup.select_one('meta[property="og:image"]')
    img_url = og_img["content"] if og_img and og_img.get("content") else ""
    if (
        not img_url
        or "og_default" in img_url
        or "naver_news" in img_url
        or "pstatic.net/static/news" in img_url
    ):
      img_url = ""

    body_el = (
        soup.select_one("#dic_area")
        or soup.select_one("#articeBody")
        or soup.select_one("#newsEndContents")
    )
    if body_el:
      for tag in body_el.select(
          "script, style, span.end_photo_org, em.img_desc, table,"
          " .media_end_linked_more"
      ):
        tag.decompose()
      full_text = body_el.get_text("\n", strip=True)
    else:
      full_text = fallback_lede

    raw_chunks = re.split(r"(?<=[.!?다])\s+|\n+", full_text)
    sentences = []
    for chunk in raw_chunks:
      c = clean_sentence(chunk)
      if 22 <= len(c) <= 165 and not any(
          skip in c
          for skip in [
              "무단 전재",
              "재배포 금지",
              "ⓒ",
              "저작권자",
              "구독해주세요",
              "사진=",
              "제공=",
          ]
      ):
        if c not in sentences:
          sentences.append(c)

    return (
        sentences if sentences else [clean_sentence(fallback_lede)]
    ), img_url
  except Exception:
    return [clean_sentence(fallback_lede)], ""


def build_deep_history_and_terms(title: str, sentences: list, cat_name: str):
  # 1. 핵심 3줄 요약
  summary_list = sentences[:3] if len(sentences) >= 3 else sentences[:]
  while len(summary_list) < 3:
    summary_list.append(
        f"'{title[:22]}...' 사안을 둘러싼 세부 내용과 후속 조치가 주목받고"
        " 있습니다."
    )

  # 2. [사건의 발단(왜 일어났나)] & [이전 경과(과거 어떤 일이 있었나)]
  cause_sents = [
      s
      for s in sentences
      if any(
          k in s
          for k in [
              "때문",
              "원인",
              "발단",
              "배경",
              "영향",
              "이유",
              "위해",
              "여파",
              "요구",
              "맞서",
              "갈등",
              "우려",
              "지적",
          ]
      )
  ]
  history_sents = [
      s
      for s in sentences
      if any(
          k in s
          for k in [
              "앞서",
              "지난",
              "개월",
              "연속",
              "당초",
              "이후",
              "그동안",
              "부결",
              "결렬",
              "이어온",
              "진통",
              "끝에",
              "1차",
              "작년",
              "지난해",
              "년",
          ]
      )
  ]

  cause_part = (
      cause_sents[0]
      if cause_sents
      else (sentences[1] if len(sentences) > 1 else sentences[0])
  )
  history_part = next(
      (hs for hs in history_sents if hs != cause_part),
      sentences[3] if len(sentences) > 3 else "",
  )

  if history_part:
    bg_text = (
        f"▶ [왜 일어났나요? (사건의 발단)] {cause_part}  "
        f"▶ [이전에 어떤 일이 있었나요? (경과)] {history_part}"
    )
  else:
    bg_text = f"▶ [왜 일어났나요? (사건의 발단 및 배경)] {cause_part}"

  # 3. 기사에 나오는 전문 용어의 정확한 정의
  terms_list = []
  full_joined = title + " " + " ".join(sentences)

  # (A) 내장 전문용어 사전 매칭
  for term_key, term_def in CORE_TERM_DICT.items():
    if term_key in full_joined:
      terms_list.append({"name": f"📖 {term_key}", "desc": term_def})
    if len(terms_list) >= 2:
      break

  # (B) 기사 속 괄호 전문용어(예: 인플레이션 감축법(IRA)) 자동 추출
  bracket_terms = re.findall(
      r"([가-힣A-Za-z0-9\s]{2,12})\(([A-Za-z0-9가-힣\s·\-]{2,18})\)",
      full_joined,
  )
  for kor, inside in bracket_terms:
    kor_c, in_c = kor.strip(), inside.strip()
    if any(
        skip in kor_c + in_c
        for skip in ["제공", "사진", "연합뉴스", "뉴시스", "뉴스1", "이미지", "기자"]
    ):
      continue
    if len(kor_c) >= 2 and not any(kor_c in t["name"] for t in terms_list):
      matched_s = next(
          (s for s in sentences if kor_c in s),
          f"본문에서 '{kor_c}({in_c})' 사안으로 다루어진 핵심 전문 용어.",
      )
      terms_list.append({"name": f"📖 {kor_c} ({in_c})", "desc": matched_s})
    if len(terms_list) >= 3:
      break

  # (C) 기사 속 핵심 수치 변화 및 향후 전망 보충
  if len(terms_list) < 3:
    num_s = next(
        (
            s
            for s in sentences
            if re.search(r"\d+(\.\d+)?\s*(%|배|조|억|만\s*원|건|회|명)", s)
        ),
        "",
    )
    if num_s:
      terms_list.append({"name": "📊 사건 핵심 지표·수치", "desc": num_s})

  if len(terms_list) < 3:
    outlook = next(
        (
            s
            for s in reversed(sentences)
            if any(
                k in s
                for k in ["전망", "계획", "예정", "방침", "과제", "기대", "우려"]
            )
        ),
        sentences[-1] if sentences else title,
    )
    terms_list.append({"name": "🔍 향후 전망 및 파급효과", "desc": outlook}
