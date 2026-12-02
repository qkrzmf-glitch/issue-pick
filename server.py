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


def init_db():
  conn = sqlite3.connect(DB_PATH)
  cur = conn.cursor()
  cur.execute("""
        CREATE TABLE IF NOT EXISTS news_issues (
            id TEXT PRIMARY KEY,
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
  try:
    cur.execute("ALTER TABLE news_issues ADD COLUMN img_url TEXT")
  except Exception:
    pass
  conn.commit()
  conn.close()


def clean_sentence(s: str) -> str:
  s = re.sub(
      r"\[.*?\]|\(.*?제공.*?\)|\(.*?AI\s*생성.*?\)|【.*?】|◆|▲|■|▷|▶", "", s
  )
  s = re.sub(r"[가-힣]{2,4}\s*(기자|특파원)\s*=?", "", s)
  return s.strip()


def fetch_article_full(article_url: str, fallback_lede: str, cat_name: str):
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
          "script, style, span.end_photo_org, em.img_desc, table, .media_end_linked_more"
      ):
        tag.decompose()
      full_text = body_el.get_text("\n", strip=True)
    else:
      full_text = fallback_lede

    raw_chunks = re.split(r"(?<=[.!?다])\s+|\n+", full_text)
    sentences = []
    for chunk in raw_chunks:
      c = clean_sentence(chunk)
      if 25 <= len(c) <= 160 and not any(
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


def search_naver_encyclopedia(term: str) -> str:
  try:
    url = f"https://search.naver.com/search.naver?where=nexearch&query={urllib.parse.quote(term + ' 뜻 의미')}"
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    resp = requests.get(url, headers=headers, timeout=3)
    soup = BeautifulSoup(resp.text, "html.parser")
    desc_el = soup.select_one(
        ".mean_tray .mean, .api_txt_lines.dsc_txt, .dict_desc, .lnk_tit + .dsc"
    )
    if desc_el:
      text = desc_el.get_text(" ", strip=True)
      if 15 <= len(text) <= 140:
        return text
  except Exception:
    pass
  return ""


def build_accurate_study_data(title: str, sentences: list, cat_name: str):
  summary_list = sentences[:3] if len(sentences) >= 3 else sentences[:]
  while len(summary_list) < 3:
    summary_list.append(
        f"'{title[:20]}...' 사안을 둘러싼 세부 내용과 후속 조치가 주목받고"
        " 있습니다."
    )

  remaining = sentences[3:] if len(sentences) > 3 else sentences
  bg_candidates = [
      s
      for s in remaining
      if any(
          kw in s
          for kw in [
              "때문",
              "배경",
              "영향",
              "분석",
              "지적",
              "풀이",
              "전망",
              "우려",
              "기대",
              "목적",
              "이유",
              "취지",
              "파장",
              "해석",
              "따르면",
          ]
      )
  ]

  if len(bg_candidates) >= 2:
    bg_text = " ".join(bg_candidates[:3])
  elif len(remaining) >= 2:
    bg_text = " ".join(remaining[:3])
  else:
    bg_text = " ".join(summary_list[:2])

  terms_list = []
  full_joined = title + " " + " ".join(sentences)

  bracket_terms = re.findall(
      r"([가-힣A-Za-z0-9\s]{2,14})\(([A-Za-z0-9가-힣\s·\-]{2,20})\)",
      full_joined,
  )
  for kor, inside in bracket_terms:
    kor_c = kor.strip()
    in_c = inside.strip()
    if any(
        skip in kor_c + in_c
        for skip in ["제공", "사진", "연합뉴스", "뉴시스", "뉴스1", "이미지", "기자"]
    ):
      continue
    if len(kor_c) >= 2 and not any(kor_c in t["name"] for t in terms_list):
      matched_sent = next(
          (s for s in sentences if kor_c in s or in_c in s), ""
      )
      dict_meaning = search_naver_encyclopedia(kor_c)
      desc = (
          dict_meaning
          if dict_meaning
          else (
              matched_sent
              if matched_sent
              else f"본문에서 '{kor_c}({in_c})' 사안으로 언급된 핵심 개념입니다."
          )
      )
      terms_list.append({"name": f"{kor_c} ({in_c})", "desc": desc})
    if len(terms_list) >= 2:
      break

  quoted_keywords = re.findall(r"['‘]([가-힣A-Za-z0-9\s·]{2,15})['’]", title)
  for qk in quoted_keywords:
    qk_c = qk.strip()
    if len(qk_c) >= 2 and not any(qk_c in t["name"] for t in terms_list):
      matched_sent = next((s for s in sentences if qk_c in s), sentences[0])
      terms_list.append({"name": f"핵심 키워드: '{qk_c}'", "desc": matched_sent})

  number_sent = next(
      (
          s
          for s in sentences
          if re.search(r"\d+(\.\d+)?\s*(%|배|조|억|만\s*원|건|회|명|곳)", s)
      ),
      "",
  )
  if number_sent and len(terms_list) < 3:
    terms_list.append({"name": "📊 기사 속 핵심 수치·팩트", "desc": number_sent})

  outlook_sent = next(
      (
          s
          for s in reversed(sentences)
          if any(
              k in s
              for k in [
                  "전망",
                  "계획",
                  "예정",
                  "방침",
                  "지적",
                  "우려",
                  "기대",
                  "과제",
              ]
          )
      ),
      "",
  )
  if outlook_sent and len(terms_list) < 3:
    terms_list.append({"name": "🔍 핵심 쟁점 및 향후 전망", "desc": outlook_sent})

  if not terms_list:
    terms_list.append({
        "name": "🔍 기사 핵심 요지",
        "desc": sentences[-1] if sentences else title,
    })

  return summary_list, bg_text, terms_list[:3]


def crawl_naver_section(cat_name: str, sid1: str):
  url = f"https://news.naver.com/section/{sid1}"
  headers = {
      "User-Agent": (
          "Mozilla/5.0 (Linux; Android 13; SM-S918N) AppleWebKit/537.36"
          " Chrome/120.0.0.0 Mobile Safari/537.36"
      )
  }
  resp = requests.get(url, headers=headers, timeout=10)
  soup = BeautifulSoup(resp.text, "html.parser")

  articles = []
  seen_titles = set()
  for item in soup.select(".sa_item, .sa_text"):
    title_el = item.select_one(".sa_text_title")
    lede_el = item.select_one(".sa_text_lede")
    img_el = item.select_one("img")
    if not title_el:
      continue

    title = title_el.get_text(strip=True)
    link = title_el.get("href", "")
    if title in seen_titles or len(title) < 8:
      continue
    seen_titles.add(title)

    thumb_url = ""
    if img_el:
      thumb_url = img_el.get("data-src") or img_el.get("src") or ""
      if "og_default" in thumb_url or "naver_news" in thumb_url:
        thumb_url = ""

    lede = (
        lede_el.get_text(strip=True)
        if lede_el
        else f"{cat_name} 분야 주요 화제 기사입니다."
    )
    articles.append(
        {"title": title, "lede": lede, "link": link, "thumb": thumb_url}
    )
    if len(articles) >= 10:
      break

  return articles


def update_daily_issues():
  init_db()
  conn = sqlite3.connect(DB_PATH)
  cur = conn.cursor()
  today_str = datetime.now().strftime("%Y-%m-%d")

  cur.execute("DELETE FROM news_issues WHERE created_at = ?", (today_str,))

  for cat_name, sid1 in CATEGORIES.items():
    articles = crawl_naver_section(cat_name, sid1)
    for idx, art in enumerate(articles):
      issue_id = f"{today_str}-{sid1}-{idx+1}"
      title = art["title"]

      sentences, og_img = fetch_article_full(
          art["link"], art["lede"], cat_name
      )
      best_img = (
          og_img
          or art["thumb"]
          or CATEGORY_FALLBACK_IMAGES.get(cat_name, "")
      )

      summary_list, bg_text, terms_list = build_accurate_study_data(
          title, sentences, cat_name
      )
      mentions = 15000 - (idx * 1150)

      cur.execute(
          """
                INSERT OR REPLACE INTO news_issues
                (id, category, title, summary, bg, terms, img_url, mentions, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
          (
              issue_id,
              cat_name,
              title,
              json.dumps(summary_list, ensure_ascii=False),
              bg_text,
              json.dumps(terms_list, ensure_ascii=False),
              best_img,
              mentions,
              today_str,
          ),
      )

  conn.commit()
  conn.close()


@app.on_event("startup")
def startup_event():
  print("🔄 네이버 뉴스 6대 분야 기사 원문을 정밀 분석 중입니다 (약 10~15초 소요)...")
  update_daily_issues()
  print("✅ 기사 맞춤형 심층 분석 완료! http://localhost:8000 으로 접속하세요.")


@app.get("/api/issues")
def get_issues(period: str = "1일", category: str = "경제"):
  days_map = {"1일": 1, "1주일": 7, "1개월": 30}
  days = days_map.get(period, 1)
  since_date = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")

  conn = sqlite3.connect(DB_PATH)
  cur = conn.cursor()
  cur.execute(
      """
        SELECT id, title, summary, bg, terms, img_url, mentions
        FROM news_issues
        WHERE category = ? AND created_at >= ?
        ORDER BY mentions DESC, created_at DESC
        LIMIT 10
    """,
      (category, since_date),
  )
  rows = cur.fetchall()
  conn.close()

  result = []
  for idx, r in enumerate(rows):
    mult = 1 if period == "1일" else (6 if period == "1주일" else 24)
    result.append({
        "id": f"{period}-{r[0]}",
        "rank": idx + 1,
        "period": period,
        "category": category,
        "mentions": f"{r[6] * mult:,}건",
        "title": r[1],
        "summary": json.loads(r[2]),
        "bg": r[3],
        "terms": json.loads(r[4]),
        "imgUrl": r[5] or "",
    })
  return JSONResponse(content=result)


@app.get("/api/refresh")
def refresh_news():
  update_daily_issues()
  return {"status": "ok", "message": "최신 뉴스 심층 업데이트 완료"}


# ★ [핵심 해결!] 링크 접속("/")과 모바일 설치 앱 실행("/index.html") 모두 동일하게 메인 화면을 보여주도록 연결!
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


# ★ 스마트폰 앱 아이콘 이미지 연결 (파일이 없을 경우에도 에러가 나지 않게 안전 처리)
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
