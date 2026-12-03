from datetime import datetime, timedelta
import io
import json
import os
import re
import sqlite3
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
import zlib
from bs4 import BeautifulSoup
from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
import olefile
from pypdf import PdfReader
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
    "경제": "https://images.unsplash.com/photo-1611974789855-9c2a0a7236a3?auto=format&fit=crop&w=800&q=80",
    "정치": "https://images.unsplash.com/photo-1541872703-74c5e44368f9?auto=format&fit=crop&w=800&q=80",
    "사회": "https://images.unsplash.com/photo-1517048676732-d65bc937f952?auto=format&fit=crop&w=800&q=80",
    "생활/문화": "https://images.unsplash.com/photo-1513694203232-719a280e022f?auto=format&fit=crop&w=800&q=80",
    "세계": "https://images.unsplash.com/photo-1526778548025-fa2f459cd5c1?auto=format&fit=crop&w=800&q=80",
    "IT/과학": "https://images.unsplash.com/photo-1518770660439-4636190af475?auto=format&fit=crop&w=800&q=80",
}

CORE_TERM_DICT = {
    "세액공제": "산출된 세금에서 일정 금액을 직접 깎아주는 제도로, 기업의 설비 투자나 국내 생산을 유도하는 핵심 세제 혜택.",
    "단체교섭": "노동조합이 사용자(회사)와 임금, 근로시간, 복지 등 근로조건에 관해 협상하고 합의하는 법적 절차.",
    "잠정합의안": "노사 대표단이 교섭 끝에 일차적으로 도출한 합의안으로, 조합원 찬반 투표를 통과해야 최종 확정됨.",
    "파업": "노동자들이 근로조건 개선이나 요구사항 관철을 위해 집단적으로 업무를 중단하는 쟁의행위.",
    "기준금리": "한국은행이 금융기관과 거래할 때 기준이 되는 정책 금리로, 시중 예금·대출 금리의 뿌리가 됨.",
    "환율": "자국 화폐(원화)와 외국 화폐(달러 등)의 교환 비율로, 수출입 기업의 채산성과 수입 물가에 직결됨.",
    "인플레이션": "통화량 팽창이나 원자재 가격 상승 등으로 화폐 가치가 떨어지고 전반적인 물가가 지속적으로 오르는 현상.",
    "IRA": "미국의 '인플레이션 감축법'으로, 자국 및 우방국에서 생산·조립된 전기차·배터리에만 보조금과 세액공제를 주는 법안.",
    "보조금": "정부가 특정 산업 육성이나 물가 안정, 친환경 보급 등을 목적으로 기업이나 소비자에게 지원하는 자금.",
    "관세": "국가 간 무역에서 국경을 통과하는 수입 물품에 부과하는 세금으로, 자국 산업 보호 수단으로 활용됨.",
    "무역수지": "일정 기간 한 나라의 상품 수출액에서 수입액을 뺀 차액으로, 수출이 많으면 흑자, 수입이 많으면 적자라고 함.",
    "HBM": "고대역폭메모리(High Bandwidth Memory)로, 여러 개의 D램을 수직으로 쌓아 AI 데이터 처리 속도를 극대화한 차세대 반도체.",
    "파운드리": "반도체 설계 전문 기업으로부터 도면을 받아 생산만 전담하는 반도체 위탁 제조 산업.",
    "온디바이스": "외부 클라우드 서버를 거치지 않고 스마트폰·PC 등 기기 자체 칩셋에서 AI 연산을 직접 처리하는 기술.",
    "DSR": "총부채원리금상환비율로, 대출자의 연간 소득 대비 모든 대출의 원금과 이자 상환액이 차지하는 비율.",
    "전세대출": "주택 임차인이 전세 보증금을 마련하기 위해 은행 및 보증기관의 보증을 통해 빌리는 주택금융 자금.",
    "공매도": "주가가 하락할 것을 예상하고 주식을 빌려서 먼저 판 뒤, 나중에 싼값에 사서 갚아 차익을 얻는 투자 기법.",
    "상법": "기업의 지배구조, 주주 권리, 이사의 충실 의무 등 상거래와 회사 운영의 기본 원칙을 규정한 법률.",
    "본회의": "국회의원 전원으로 구성되어 상임위원회를 통과한 법률안이나 예산안을 최종 심의·표결하는 최고 의결 회의.",
    "추경": "추가경정예산의 줄임말로, 이미 확정된 본예산에 경기 침체나 재난 등 부득이한 사유가 생겼을 때 추가로 편성하는 예산.",
    "특검": "특별검사의 줄임말로, 고위 공직자 비리나 정치적 중대 사건을 기존 검찰과 독립하여 수사하도록 임명된 검사.",
    "탄핵": "일반 사법 절차로 처벌하기 어려운 고위 공직자나 법관이 중대한 위법을 저질렀을 때 국회가 파면을 소추하는 제도.",
    "구속영장": "범죄 혐의가 중대하고 증거인멸이나 도주 우려가 있는 피의자를 강제로 구금하기 위해 법원이 발부하는 명령서.",
    "기소": "검사가 범죄 혐의가 있다고 판단되는 피의자에 대해 법원에 정식 재판을 청구하는 절차.",
    "의대증원": "필수의료 및 지역의료 인력 부족을 해결하기 위해 의과대학 신입생 모집 정원을 늘리는 정부 보건의료 정책.",
    "국민연금": "국민이 소득 활동을 할 때 보험료를 납부했다가 노령·장애·사망 시 연금을 지급받아 기본 생활을 유지하는 사회보험.",
    "점유율": "전체 시장의 총판매량이나 매출액 중에서 특정 기업이나 브랜드의 제품이 차지하는 비율.",
    "내수": "수출과 반대되는 개념으로, 국내에서 생산된 상품이나 서비스가 국내 시장에서 소비되는 수요.",
}

PC_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36"
}


def init_db():
  conn = sqlite3.connect(DB_PATH, timeout=15)
  cur = conn.cursor()
  cur.execute("""
        CREATE TABLE IF NOT EXISTS news_issues_v5 (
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


def clean_text(s: str) -> str:
  s = re.sub(r"\[.*?\]|\(.*?제공.*?\)|\(.*?AI\s*생성.*?\)|【.*?】|◆|▲|■|▷|▶", "", s)
  s = re.sub(r"[가-힣]{2,4}\s*(기자|특파원)\s*=?", "", s)
  return s.strip()


def build_fast_deep_study(title: str, lede: str, cat_name: str, period: str):
  clean_t = clean_text(title)
  clean_l = clean_text(lede)

  parts = [p.strip() for p in re.split(r"(?<=[.!?다])\s+", clean_l) if len(p.strip()) > 10]
  summary_list = []
  if parts:
    summary_list.extend(parts[:2])
  else:
    summary_list.append(clean_l if clean_l else clean_t)

  summary_list.append(f"[{cat_name}] {period} 기준 관련 후속 보도와 검색 관심도가 집중된 핵심 사안입니다.")
  if len(summary_list) < 3:
    summary_list.append("하단 [관련 뉴스 검색]을 누르면 전체 언론사별 상세 보도와 후속 기사를 즉시 확인할 수 있습니다.")

  combined = f"{clean_t} {clean_l}"
  bg_text = (
      f"▶ [왜 일어났나요? (사건의 발단)] '{clean_t}' 사안은 {clean_l} "
      f"▶ [이전 경과 및 배경] 최근 {cat_name} 분야에서 누적되어 온 제도적·시장적 쟁점이 맞물리며 불거진 이슈로, 이해관계자 간 논의와 후속 대책이 {period} 내내 주요 화두로 다루어지고 있습니다."
  )

  terms_list = []
  for term_key, term_def in CORE_TERM_DICT.items():
    if term_key in combined:
      terms_list.append({"name": f"📖 {term_key}", "desc": term_def})
    if len(terms_list) >= 2:
      break

  brackets = re.findall(r"([가-힣A-Za-z0-9\s]{2,12})\(([A-Za-z0-9가-힣\s·\-]{2,18})\)", combined)
  for kor, inside in brackets:
    kor_c, in_c = kor.strip(), inside.strip()
    if any(skip in kor_c + in_c for skip in ["제공", "사진", "연합뉴스", "이미지", "기자"]):
      continue
    if len(kor_c) >= 2 and not any(kor_c in t["name"] for t in terms_list):
      terms_list.append({
          "name": f"📖 {kor_c} ({in_c})",
          "desc": f"이번 기사에서 '{kor_c}({in_c})' 사안으로 집중 조명된 핵심 시사 개념입니다.",
      })

  quotes = re.findall(r"['‘]([가-힣A-Za-z0-9\s·]{2,16})['’]", clean_t)
  for q in quotes:
    q_c = q.strip()
    if len(q_c) >= 2 and not any(q_c in t["name"] for t in terms_list):
      terms_list.append({
          "name": f"🔑 핵심 키워드: '{q_c}'",
          "desc": f"이번 사건의 핵심 쟁점인 '{q_c}'을(를) 둘러싸고 정책적·시장적 파급효과가 주목받고 있습니다.",
      })

  if len(terms_list) < 2:
    terms_list.append({
        "name": f"🔍 [{cat_name}] 핵심 관전 포인트",
        "desc": f"향후 관련 부처 및 업계의 후속 조치에 따라 {cat_name} 전반에 미칠 파급력을 주시해야 합니다.",
    })

  return summary_list[:3], bg_text, terms_list[:3]


def crawl_naver_fast(cat_name: str, sid1: str, period_type: str):
  candidates = []
  seen_titles = set()

  if period_type in ["1주일", "1개월"]:
    days_ago = 4 if period_type == "1주일" else 20
    target_date = (datetime.now() - timedelta(days=days_ago)).strftime("%Y%m%d")
    arch_url = f"https://news.naver.com/main/list.naver?mode=LSD&mid=sec&sid1={sid1}&date={target_date}"
    try:
      resp = requests.get(arch_url, headers=PC_HEADERS, timeout=4)
      soup = BeautifulSoup(resp.text, "html.parser")
      for idx, li in enumerate(soup.select(".type06_headline li, .type06 li")):
        a_tags = li.select("dt a")
        if not a_tags:
          continue
        title = a_tags[-1].get_text(strip=True)
        if not title or title in seen_titles or len(title) < 8:
          continue
        seen_titles.add(title)

        lede_el = li.select_one("dd .lede")
        img_el = li.select_one("dt.photo img")
        thumb_url = img_el.get("src", "") if img_el else ""
        if "type=" in thumb_url:
          thumb_url = re.sub(r"type=.*", "type=w647", thumb_url)
        lede = lede_el.get_text(strip=True) if lede_el else ""

        mult = 6 if period_type == "1주일" else 22
        score = (18500 - idx * 950) * mult
        candidates.append({"title": title, "lede": lede, "thumb": thumb_url, "score": score})
        if len(candidates) >= 10:
          break
    except Exception:
      pass

  if len(candidates) < 10:
    try:
      sec_url = f"https://news.naver.com/section/{sid1}"
      resp = requests.get(sec_url, headers=PC_HEADERS, timeout=4)
      soup = BeautifulSoup(resp.text, "html.parser")
      all_items = soup.select(".sa_item")

      if period_type == "1일":
        slice_items = all_items[:15]
      elif period_type == "1주일":
        slice_items = all_items[10:25] if len(all_items) > 12 else all_items
      else:
        slice_items = all_items[18:35] if len(all_items) > 20 else list(reversed(all_items))

      for idx, item in enumerate(slice_items):
        if len(candidates) >= 10:
          break
        title_el = item.select_one(".sa_text_title")
        lede_el = item.select_one(".sa_text_lede")
        img_el = item.select_one("img")
        cluster_el = item.select_one(".sa_text_cluster_num")
        if not title_el:
          continue

        title = title_el.get_text(strip=True)
        if not title or title in seen_titles or len(title) < 8:
          continue
        seen_titles.add(title)

        cluster_cnt = (
            int(re.sub(r"\D", "", cluster_el.get_text()))
            if cluster_el and re.sub(r"\D", "", cluster_el.get_text())
            else (16 - idx)
        )
        mult = 1 if period_type == "1일" else (6 if period_type == "1주일" else 22)
        score = ((cluster_cnt * 950) + max(1, 18 - idx) * 350) * mult

        thumb_url = (img_el.get("data-src") or img_el.get("src") or "") if img_el else ""
        if "type=" in thumb_url:
          thumb_url = re.sub(r"type=.*", "type=w647", thumb_url)
        lede = lede_el.get_text(strip=True) if lede_el else ""
        candidates.append({"title": title, "lede": lede, "thumb": thumb_url, "score": score})
    except Exception:
      pass

  candidates.sort(key=lambda x: x["score"], reverse=True)
  return candidates[:10]


def ensure_period_data(period: str, category: str):
  init_db()
  today_str = datetime.now().strftime("%Y-%m-%d")
  conn = sqlite3.connect(DB_PATH, timeout=15)
  cur = conn.cursor()
  cur.execute(
      "SELECT COUNT(*) FROM news_issues_v5 WHERE period_type=? AND category=? AND created_at=?",
      (period, category, today_str),
  )
  cnt = cur.fetchone()[0]

  if cnt == 0:
    sid1 = CATEGORIES.get(category, "101")
    articles = crawl_naver_fast(category, sid1, period)
    for idx, art in enumerate(articles):
      issue_id = f"{today_str}-{period}-{sid1}-{idx+1}"
      title = art["title"]
      best_img = art["thumb"] or CATEGORY_FALLBACK_IMAGES.get(category, "")
      summary_list, bg_text, terms_list = build_fast_deep_study(title, art["lede"], category, period)

      cur.execute(
          """
                INSERT OR REPLACE INTO news_issues_v5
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


# ★ [핵심 기능 1] HWP / HWPX 첨부파일 텍스트 자동 해독기
def extract_text_from_hwp_bytes(file_bytes: bytes) -> str:
  # 1. 최신 개방형 한글(.hwpx - ZIP+XML 구조) 해독
  if zipfile.is_zipfile(io.BytesIO(file_bytes)):
    try:
      texts = []
      with zipfile.ZipFile(io.BytesIO(file_bytes)) as zf:
        for name in sorted(zf.namelist()):
          if "section" in name.lower() and name.endswith(".xml"):
            xml_data = zf.read(name)
            root = ET.fromstring(xml_data)
            for elem in root.iter():
              if elem.text and elem.text.strip():
                texts.append(elem.text.strip())
      if texts:
        return "\n".join(texts)
    except Exception:
      pass

  # 2. 일반 한글(.hwp - OLE 복합문서 구조) 해독
  try:
    if olefile.isOleFile(io.BytesIO(file_bytes)):
      ole = olefile.OleFileIO(io.BytesIO(file_bytes))
      if ole.exists("PrvText"):
        prv_data = ole.openstream("PrvText").read()
        prv_text = prv_data.decode("utf-16-le", errors="ignore")
        prv_text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", prv_text).strip()
        if len(prv_text) > 30:
          ole.close()
          return prv_text

      header = ole.openstream("FileHeader").read()
      is_compressed = (header[36] & 1) == 1
      body_texts = []
      for entry in ole.listdir():
        if entry[0] == "BodyText":
          data = ole.openstream(entry).read()
          if is_compressed:
            try:
              data = zlib.decompress(data, -15)
            except Exception:
              continue
          decoded = data.decode("utf-16-le", errors="ignore")
          cleaned = re.findall(r"[가-힣A-Za-z0-9\s.,()\-~:%㎡·'\"\[\]/]+", decoded)
          for chunk in cleaned:
            c_str = re.sub(r"\s+", " ", chunk).strip()
            if len(c_str) >= 6:
              body_texts.append(c_str)
      ole.close()
      if body_texts:
        return "\n".join(body_texts)
  except Exception:
    pass
  return ""


# ★ [핵심 기능 2] PDF 첨부파일 텍스트 자동 해독기 (첫 5페이지 초고속 추출)
def extract_text_from_pdf_bytes(file_bytes: bytes) -> str:
  try:
    reader = PdfReader(io.BytesIO(file_bytes))
    texts = []
    for page in reader.pages[:5]:
      page_txt = page.extract_text()
      if page_txt and page_txt.strip():
        texts.append(page_txt.strip())
    return "\n".join(texts)
  except Exception:
    return ""


WONJU_BOARDS = {
    "공고": {"bbsNo": "140", "key": "216"},
    "고시": {"bbsNo": "141", "key": "217"},
}


def crawl_wonju_list(board_type: str = "공고", keyword: str = ""):
  info = WONJU_BOARDS.get(board_type, WONJU_BOARDS["공고"])
  bbs_no, key_no = info["bbsNo"], info["key"]
  encoded_kw = urllib.parse.quote(keyword) if keyword else ""

  list_url = (
      f"https://www.wonju.go.kr/www/selectBbsNttList.do?"
      f"bbsNo={bbs_no}&key={key_no}&pageUnit=15&searchCnd=all&searchKrwd={encoded_kw}&pageIndex=1"
  )
  items = []
  try:
    resp = requests.get(list_url, headers=PC_HEADERS, timeout=6)
    soup = BeautifulSoup(resp.text, "html.parser")

    for tr in soup.select("table.bbs_default tbody tr, table tbody tr"):
      a_tag = tr.select_one("td.subject a, td.p-subject a, a[href*='selectBbsNttView.do']")
      if not a_tag:
        continue

      title = re.sub(r"\s+", " ", a_tag.get_text(" ", strip=True)).replace("새글", "").strip()
      href = a_tag.get("href", "")
      ntt_match = re.search(r"nttNo=(\d+)", href)
      if not ntt_match:
        onclick = a_tag.get("onclick", "")
        ntt_match = re.search(r"(\d{5,8})", onclick)
      ntt_no = ntt_match.group(1) if ntt_match else ""

      tds = [td.get_text(" ", strip=True) for td in tr.select("td")]
      dept, reg_date, notice_no = "", "", ""
      for td_txt in tds:
        if re.match(r"202\d[-./]\d{2}[-./]\d{2}", td_txt):
          reg_date = td_txt
        elif any(d_kw in td_txt for d_kw in ["과", "소", "단", "실", "읍", "면", "동", "센터", "원주시"]):
          if td_txt != title and len(td_txt) <= 15:
            dept = td_txt
        elif "제20" in td_txt or "호" in td_txt:
          if td_txt != title and len(td_txt) <= 20:
            notice_no = td_txt

      view_url = (
          f"https://www.wonju.go.kr/www/selectBbsNttView.do?key={key_no}&bbsNo={bbs_no}&nttNo={ntt_no}"
          if ntt_no
          else list_url
      )

      items.append({
          "nttNo": ntt_no,
          "bbsNo": bbs_no,
          "key": key_no,
          "boardType": board_type,
          "title": title,
          "dept": dept or "원주시청 담당부서",
          "date": reg_date or datetime.now().strftime("%Y-%m-%d"),
          "noticeNo": notice_no or f"원주시 {board_type}",
          "viewUrl": view_url,
      })
      if len(items) >= 12:
        break
  except Exception:
    pass

  return items


def fetch_wonju_detail(bbs_no: str, key_no: str, ntt_no: str):
  view_url = f"https://www.wonju.go.kr/www/selectBbsNttView.do?key={key_no}&bbsNo={bbs_no}&nttNo={ntt_no}"
  try:
    resp = requests.get(view_url, headers=PC_HEADERS, timeout=6)
    soup = BeautifulSoup(resp.text, "html.parser")

    # 1. 웹페이지 본문 추출
    content_el = soup.select_one("td.bbs_content, .bbs_content, .p-table__content, #bbs_ntt_cn, .ntt_cn_container")
    raw_text = ""
    if content_el:
      for tag in content_el.select("script, style"):
        tag.decompose()
      raw_text = content_el.get_text("\n", strip=True)

    # 2. 첨부파일 다운로드 링크 & 원주시청 공식 [바로보기] 웹뷰어 링크 동시 추출
    files = []
    seen_fUrls = set()
    for a in soup.select("a[href*='downloadBbsFile.do'], a[href*='FileDown']"):
      f_name = re.sub(r"\s+", " ", a.get_text(" ", strip=True)).replace("바로보기", "").strip()
      f_href = a.get("href", "")
      if not f_href or "javascript" in f_href.lower():
        continue
      full_f_url = urllib.parse.urljoin("https://www.wonju.go.kr/www/", f_href)
      if full_f_url not in seen_fUrls and len(f_name) >= 2:
        seen_fUrls.add(full_f_url)
        preview_url = ""
        parent = a.parent
        if parent:
          prev_a = parent.select_one("a[href*='preview'], a[href*='docViewer'], a[onclick*='preview'], a[title*='새창']")
          if prev_a and prev_a.get("href") and not prev_a.get("href").startswith("javascript"):
            preview_url = urllib.parse.urljoin("https://www.wonju.go.kr/www/", prev_a.get("href"))
        files.append({"name": f_name, "url": full_f_url, "previewUrl": preview_url})

    # 3. ★ 첨부된 HWP / HWPX / PDF 파일을 직접 다운로드해 공고문 텍스트 자동 해독!
    doc_extracted_text = ""
    for f in files:
      fname_lower = f["name"].lower()
      if any(ext in fname_lower for ext in [".hwp", ".hwpx", ".pdf"]):
        try:
          f_resp = requests.get(f["url"], headers=PC_HEADERS, timeout=5)
          if f_resp.status_code == 200 and len(f_resp.content) < 8 * 1024 * 1024:
            if ".pdf" in fname_lower:
              doc_extracted_text = extract_text_from_pdf_bytes(f_resp.content)
            else:
              doc_extracted_text = extract_text_from_hwp_bytes(f_resp.content)
            if len(doc_extracted_text) > 30:
              break
        except Exception:
          continue

    combined_text = (raw_text + "\n" + doc_extracted_text).strip()
    lines = [
        re.sub(r"\s+", " ", ln).strip()
        for ln in combined_text.split("\n")
        if len(ln.strip()) >= 6
        and not any(skip in ln for skip in ["이전글", "다음글", "목록보기", "담당부서", "최종수정일", "공공누리"])
    ]

    unique_lines = []
    for ln in lines:
      if ln not in unique_lines:
        unique_lines.append(ln)

    summary_3 = []
    for ln in unique_lines:
      if 15 <= len(ln) <= 150 and len(summary_3) < 3:
        summary_3.append(ln)
    while len(summary_3) < 3:
      summary_3.append("하단 첨부파일 또는 공고문 본문에서 세부 일정과 내역을 확인하실 수 있습니다.")

    full_body = "\n\n".join(unique_lines[:45]) if unique_lines else "스캔 이미지 또는 도면 파일입니다. 아래 첨부파일을 눌러 확인해 주세요."
    return {
        "summary": summary_3[:3],
        "body": full_body,
        "hwpExtracted": bool(doc_extracted_text),
        "files": files,
        "viewUrl": view_url,
    }
  except Exception:
    return {
        "summary": ["원주시청 홈페이지에서 상세 내용을 불러올 수 있습니다."],
        "body": "상세 본문은 원문 링크 또는 첨부파일을 확인해 주세요.",
        "hwpExtracted": False,
        "files": [],
        "viewUrl": view_url,
    }


@app.on_event("startup")
def startup_event():
  init_db()
  print("✅ 초경량 뉴스 + 원주시 HWP/PDF 통합 자동해독 서버 시작 완료!")


@app.get("/api/issues")
def get_issues(period: str = "1일", category: str = "경제"):
  ensure_period_data(period, category)
  today_str = datetime.now().strftime("%Y-%m-%d")

  conn = sqlite3.connect(DB_PATH, timeout=15)
  cur = conn.cursor()
  cur.execute(
      """
        SELECT id, title, summary, bg, terms, img_url, mentions
        FROM news_issues_v5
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


@app.get("/api/wonju")
def get_wonju_notices(board_type: str = "공고", keyword: str = ""):
  data = crawl_wonju_list(board_type, keyword)
  return JSONResponse(content=data)


@app.get("/api/wonju/detail")
def get_wonju_notice_detail(bbsNo: str = "140", key: str = "216", nttNo: str = ""):
  detail = fetch_wonju_detail(bbsNo, key, nttNo)
  return JSONResponse(content=detail)


@app.get("/api/refresh")
def refresh_news():
  init_db()
  conn = sqlite3.connect(DB_PATH, timeout=15)
  cur = conn.cursor()
  cur.execute("DELETE FROM news_issues_v5")
  conn.commit()
  conn.close()
  return {"status": "ok", "message": "전체 뉴스 캐시 초기화 완료"}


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
