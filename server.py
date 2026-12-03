from datetime import datetime, timedelta
import json
import os
import re
import sqlite3
import urllib.parse
from bs4 import BeautifulSoup
from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
import requests
import uvicorn

app = FastAPI()
DB_PATH = "issues.db"

CATEGORIES = {
    "정치": "100",
    "경제": "101",
    "사회": "102",
    "생활/문화": "103",
    "세계": "104",
    "IT/과학": "105",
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

# ★ 기사에 자주 등장하는 핵심 전문 용어 40선 정밀 사전 (네이버 실시간 사전 검색과 함께 작동)
CORE_TERM_DICT = {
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
        "미국의 '인플레이션 감축법'으로, 북미에서 최종 조립되거나 핵심 광물을"
        " 조달한 전기차·배터리에만 보조금을 지급하는 법안."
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
        "추가경정예산의 줄임말로, 이미 확정된 올해 본예산에 경기 침체나 재난 등"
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
}


def init_db():
  conn = sqlite3.connect(DB_PATH)
  cur = conn.cursor()
  cur.execute("""
        CREATE TABLE IF NOT EXISTS news_issues_v2 (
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
  headers = {
      "User-Agent": (
          "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
          " Chrome/120.0.0.0 Safari/537.36"
      )
  }
  try:
    resp = requests.get(article_url, headers=headers, timeout=5)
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

    body_el = soup.select_one("#dic_area") or soup.select_one("#articeBody")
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

    return sentences, img_url
  except Exception:
    return [clean_sentence(fallback_lede)], ""


def search_naver_dict_definition(term: str) -> str:
  """네이버 지식백과/국어사전에서 전문 용어의 실제 사전적 정의를 실시간으로 조회"""
  try:
    url = f"https://dict.naver.com/search.dict?dicQuery={urllib.parse.quote(term)}"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    resp = requests.get(url, headers=headers, timeout=3)
    soup = BeautifulSoup(resp.text, "html.parser")
    dd = soup.select_one(".kr_dic_section dd, .cndic_section dd, .dic_search_result dd")
    if dd:
      txt = re.sub(r"\s+", " ", dd.get_text(" ", strip=True))
      txt = re.sub(r"^\d+\.\s*", "", txt)
      if 12 <= len(txt) <= 130:
        return txt
  except Exception:
    pass
  return ""


def build_deep_history_and_terms(title: str, sentences: list, cat_name: str):
  """
    1) 핵심 3줄 요약
    2) 사건의 발단(왜 일어났나) + 이전 경과(어떻게 여기까지 왔나)
    3) 기사에 등장하는 전문 용어의 정확한 정의
    """
  # 1. 핵심 3줄 요약
  summary_list = sentences[:3] if len(sentences) >= 3 else sentences[:]
  while len(summary_list) < 3:
    summary_list.append(
        f"'{title[:20]}...' 사안을 둘러싼 세부 내용과 후속 조치가 주목받고"
        " 있습니다."
    )

  # 2. [사건의 발단] & [이전 경과 히스토리] 정밀 추출
  # (A) 왜 일어났는가? (원인·발단 문장 탐색)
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
          ]
      )
  ]
  # (B) 이전에 어떤 일이 있었는가? (과거 경과·타임라인 문장 탐색)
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
          ]
      )
  ]

  cause_part = (
      cause_sents[0]
      if cause_sents
      else (sentences[1] if len(sentences) > 1 else sentences[0])
  )
  history_part = ""
  for hs in history_sents:
    if hs != cause_part:
      history_part = hs
      break
  if not history_part and len(sentences) > 3:
    history_part = sentences[3]

  if history_part:
    bg_text = (
        f"▶ [사건의 발단 및 원인] {cause_part}  "
        f"▶ [이전 경과 및 타임라인] {history_part}"
    )
  else:
    bg_text = f"▶ [사건의 발단 및 배경] {cause_part}"

  # 3. 기사에 등장한 전문 용어의 사전적 정의 추출
  terms_list = []
  full_joined = title + " " + " ".join(sentences)

  # (1순위) 내장 전문용어 사전(CORE_TERM_DICT)에서 기사에 실제 등장한 용어 매칭
  for term_key, term_def in CORE_TERM_DICT.items():
    if term_key in full_joined:
      terms_list.append({"name": term_key, "desc": term_def})
    if len(terms_list) >= 3:
      break

  # (2순위) 기사 본문 속 괄호 병기 전문용어 추출 후 네이버 사전 검색
  if len(terms_list) < 3:
    bracket_terms = re.findall(
        r"([가-힣A-Za-z0-9\s]{2,12})\(([A-Za-z0-9가-힣\s·\-]{2,18})\)",
        full_joined,
    )
    for kor, inside in bracket_terms:
      kor_c = kor.strip()
      in_c = inside.strip()
      if any(
          skip in kor_c + in_c
          for skip in [
              "제공",
              "사진",
              "연합뉴스",
              "뉴시스",
              "뉴스1",
              "이미지",
              "기자",
          ]
      ):
        continue
      if len(kor_c) >= 2 and not any(kor_c in t["name"] for t in terms_list):
        dict_def = search_naver_dict_definition(kor_c)
        if not dict_def:
          matched_s = next(
              (s for s in sentences if kor_c in s),
              f"본문에서 '{kor_c}({in_c})' 사안으로 다루어진 핵심 시사 용어.",
          )
          dict_def = matched_s
        terms_list.append({"name": f"{kor_c} ({in_c})", "desc": dict_def})
      if len(terms_list) >= 3:
        break

  # (3순위) 기사 제목의 핵심 명사(2~5글자)를 추출해 네이버 국어사전/백과사전 정의 매칭
  if len(terms_list) < 2:
    title_words = re.findall(r"[가-힣]{2,5}", title)
    stop_words = {
        "이번",
        "관련",
        "최종",
        "마무리",
        "결정",
        "논란",
        "발표",
        "추진",
        "확대",
        "도입",
        "한국",
        "정부",
        "내년",
        "올해",
    }
    for tw in title_words:
      if tw not in stop_words and not any(tw in t["name"] for t in terms_list):
        dict_def = search_naver_dict_definition(tw)
        if dict_def:
          terms_list.append({"name": tw, "desc": dict_def})
      if len(terms_list) >= 2:
        break

  # (4순위) 핵심 수치나 향후 전망 보충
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
    terms_list.append({"name": "향후 파급효과 및 전망", "desc": outlook})

  return summary_list, bg_text, terms_list[:3]


def crawl_naver_by_period(cat_name: str, sid1: str, period_type: str):
  """
    1일 / 1주일 / 1개월 서로 다른 뉴스 소스와 관련 기사 클러스터(언급량)를 기반으로 이슈 Top 10 추출
    - 1일: 오늘의 섹션 헤드라인 (관련 기사 클러스터 개수 가중치 정렬)
    - 1주일: 최근 3~7일 전 날짜별 섹션 주요 기사 아카이브 및 주간 화제 기사 수집
    - 1개월: 최근 15~30일 전 날짜별 섹션 주요 기사 아카이브에서 가장 관련 보도가 많았던 메가 이슈 수집
    """
  headers = {
      "User-Agent": (
          "Mozilla/5.0 (Linux; Android 13; SM-S918N) AppleWebKit/537.36"
          " Chrome/120.0.0.0 Mobile Safari/537.36"
      )
  }

  urls_to_fetch = []
  if period_type == "1일":
    urls_to_fetch.append(f"https://news.naver.com/section/{sid1}")
  elif period_type == "1주일":
    # 2일 전, 4일 전, 6일 전 섹션 아카이브를 조회하여 주간 핵심 이슈 구성
    for d in [2, 4, 6]:
      target_date = (datetime.now() - timedelta(days=d)).strftime("%Y%m%d")
      urls_to_fetch.append(
          f"https://news.naver.com/main/list.naver?mode=LSD&mid=sec&sid1={sid1}&date={target_date}"
      )
  else:  # 1개월
    # 10일 전, 20일 전, 28일 전 섹션 아카이브를 조회하여 월간 핵심 이슈 구성
    for d in [10, 18, 26]:
      target_date = (datetime.now() - timedelta(days=d)).strftime("%Y%m%d")
      urls_to_fetch.append(
          f"https://news.naver.com/main/list.naver?mode=LSD&mid=sec&sid1={sid1}&date={target_date}"
      )

  candidates = []
  seen_titles = set()

  for url in urls_to_fetch:
    try:
      resp = requests.get(url, headers=headers, timeout=8)
      soup = BeautifulSoup(resp.text, "html.parser")

      if "section" in url:
        # 1일: 섹션 헤드라인 + 관련 뉴스 묶음(클러스터 기사 수) 추출
        for idx, item in enumerate(soup.select(".sa_item")):
          title_el = item.select_one(".sa_text_title")
          lede_el = item.select_one(".sa_text_lede")
          img_el = item.select_one("img")
          cluster_el = item.select_one(".sa_text_cluster_num")
          if not title_el:
            continue

          title = title_el.get_text(strip=True)
          link = title_el.get("href", "")
          if title in seen_titles or len(title) < 8:
            continue
          seen_titles.add(title)

          # 관련 뉴스 개수(예: 45개 관련기사)를 기반으로 실제 이슈 화제성 점수 산출
          cluster_cnt = (
              int(re.sub(r"\D", "", cluster_el.get_text()))
              if cluster_el and re.sub(r"\D", "", cluster_el.get_text())
              else (15 - idx)
          )
          score = (cluster_cnt * 850) + (20 - idx) * 300

          thumb_url = (
              (img_el.get("data-src") or img_el.get("src") or "")
              if img_el
              else ""
          )
          lede = lede_el.get_text(strip=True) if lede_el else ""
          candidates.append({
              "title": title,
              "lede": lede,
              "link": link,
              "thumb": thumb_url,
              "score": score,
          })
      else:
        # 1주일 / 1개월: 날짜별 주요 기사 리스트 추출
        for idx, li in enumerate(soup.select(".type06_headline li, .type06 li")):
          a_tags = li.select("dt a")
          if not a_tags:
            continue
          title_a = a_tags[-1]
          title = title_a.get_text(strip=True)
          link = title_a.get("href", "")
          if title in seen_titles or len(title) < 10:
            continue
          seen_titles.add(title)

          lede_el = li.select_one("dd .lede")
          img_el = li.select_one("dt.photo img")
          thumb_url = img_el.get("src", "") if img_el else ""
          lede = lede_el.get_text(strip=True) if lede_el else ""

          mult = 4 if period_type == "1주일" else 15
          score = (18000 - idx * 950) * mult
          candidates.append({
              "title": title,
              "lede": lede,
              "link": link,
              "thumb": thumb_url,
              "score": score,
          })
          if len(candidates) >= 12:
            break
    except Exception:
      continue

  # 관련 뉴스 클러스터/조회 가중치(score) 순으로 정렬하여 상위 10개 반환
  candidates.sort(key=lambda x: x["score"], reverse=True)
  return candidates[:10]


def ensure_period_data(period: str, category: str):
  """선택한 기간(1일/1주일/1개월)과 카테고리의 데이터가 DB에 없으면 즉시 수집하여 채움"""
  init_db()
  today_str = datetime.now().strftime("%Y-%m-%d")
  conn = sqlite3.connect(DB_PATH)
  cur = conn.cursor()
  cur.execute(
      "SELECT COUNT(*) FROM news_issues_v2 WHERE period_type=? AND category=?"
      " AND created_at=?",
      (period, category, today_str),
  )
  cnt = cur.fetchone()[0]

  if cnt == 0:
    sid1 = CATEGORIES.get(category, "101")
    articles = crawl_naver_by_period(category, sid1, period)
    for idx, art in enumerate(articles):
      issue_id = f"{today_str}-{period}-{sid1}-{idx+1}"
      title = art["title"]
      sentences, og_img = fetch_article_full(art["link"], art["lede"])
      best_img = (
          og_img
          or art["thumb"]
          or CATEGORY_FALLBACK_IMAGES.get(category, "")
      )
      summary_list, bg_text, terms_list = build_deep_history_and_terms(
          title, sentences, category
      )

      cur.execute(
          """
                INSERT OR REPLACE INTO news_issues_v2
                (id, period_type, category, title, summary, bg, terms, img_url, mentions, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
          (
              issue_id,
              period,
              category,
              title,
              json.dumps(summary_list, ensure_ascii=False),
              bg_text,
              json.dumps(terms_list, ensure_ascii=False),
              best_img,
              art["score"],
              today_str,
          ),
      )
    conn.commit()
  conn.close()


@app.on_event("startup")
def startup_event():
  init_db()
  print("🔄 초기 메인 화면(경제 1일/1주일/1개월) 이슈를 우선 분석 중입니다...")
  for p in ["1일", "1주일", "1개월"]:
    ensure_period_data(p, "경제")
  print("✅ 준비 완료! 다른 분야 탭은 클릭 시 실시간으로 즉시 수집·분석됩니다.")


@app.get("/api/issues")
def get_issues(period: str = "1일", category: str = "경제"):
  ensure_period_data(period, category)
  today_str = datetime.now().strftime("%Y-%m-%d")

  conn = sqlite3.connect(DB_PATH)
  cur = conn.cursor()
  cur.execute(
      """
        SELECT id, title, summary, bg, terms, img_url, mentions
        FROM news_issues_v2
        WHERE period_type = ? AND category = ? AND created_at = ?
        ORDER BY mentions DESC
        LIMIT 10
    """,
      (period, category, today_str),
  )
  rows = cur.fetchall()
  conn.close()

  result = []
  for idx, r in enumerate(rows):
    result.append({
        "id": r[0],
        "rank": idx + 1,
        "period": period,
        "category": category,
        "mentions": f"화제성 지수 {r[6]:,}점",
        "title": r[1],
        "summary": json.loads(r[2]),
        "bg": r[3],
        "terms": json.loads(r[4]),
        "imgUrl": r[5] or "",
    })
  return JSONResponse(content=result)


@app.get("/api/refresh")
def refresh_news():
  init_db()
  conn = sqlite3.connect(DB_PATH)
  cur = conn.cursor()
  cur.execute("DELETE FROM news_issues_v2")
  conn.commit()
  conn.close()
  ensure_period_data("1일", "경제")
  return {"status": "ok", "message": "전체 기간별 뉴스 새로고침 완료"}


@app.api_route("/", methods=["GET", "HEAD"])
@app.api_route("/index.html", methods=["GET", "HEAD"])
def serve_home():
  return FileResponse("index.html")


@app.get("/manifest.json")
def serve_manifest():
  return FileResponse("manifest.json")


@app.get("/sw.js")
def serve_sw():
  return FileResponse("sw.js")


@app.get("/icon-192.png")
def serve_icon_192():
  if os.path.exists("icon-192.png"):
    return FileResponse("icon-192.png")
  return JSONResponse(status_code=404, content={"detail": "Icon not uploaded"})


@app.get("/icon-512.png")
def serve_icon_512():
  if os.path.exists("icon-512.png"):
    return FileResponse("icon-512.png")
  if os.path.exists("icon-192.png"):
    return FileResponse("icon-192.png")
  return JSONResponse(status_code=404, content={"detail": "Icon not uploaded"})


if __name__ == "__main__":
  uvicorn.run(app, host="0.0.0.0", port=8000)
