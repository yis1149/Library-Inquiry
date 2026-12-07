"""
검색 결과가 X로 나오는 원인 진단 스크립트
실행: python debug_search.py
"""
import re
import urllib.parse
import time
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager

# ============================================================
# 여기에 X가 나온 책 정보를 직접 입력하세요
TEST_TITLE  = "널 만나서 행복해"
TEST_AUTHOR = "여주비"           # 없으면 "" 로 비워두세요
TEST_LIB    = "songlim"         # 테스트할 도서관: songlim / erum / dream / cni / cnl / seogu
USE_HEADLESS = False             # ★ 먼저 False(브라우저 보임)로 테스트, 결과가 나오면 headless 봇 탐지 문제!
# ============================================================

def clean_author_name(name):
    if not name:
        return ""
    name = re.sub(r"[().'?!:,&]", "", name).replace(" ", "").lower()
    suffixes = ["지음", "저자", "저", "글", "그림", "편저", "역", "옮김", "글그림", "쓰고그림"]
    suffixes.sort(key=len, reverse=True)
    for suffix in suffixes:
        if name.endswith(suffix):
            name = name[:-len(suffix)]
            break
    return name

def make_driver(headless=True):
    options = Options()
    if headless:
        options.add_argument('--headless')
    options.add_argument('--no-sandbox')
    options.add_argument('--disable-dev-shm-usage')
    # 봇 탐지 우회
    options.add_argument('--user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')
    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)
    return driver

def debug_donggu(driver, title, author, lib_prefix):
    keyword = f"{title} {author}".strip()
    code_map = {"songlim": "MA", "erum": "MG", "dream": "MI"}
    manage_code = code_map.get(lib_prefix, "MA")
    url = f"https://lib.jemulpo.go.kr/libsearch/book/bookSearchList.do?MANAGE_CODE={manage_code}&keyword={urllib.parse.quote(keyword)}"

    print(f"\n[URL] {url}")
    driver.get(url)

    try:
        WebDriverWait(driver, 10).until(
            lambda d: "검색결과가 없습니다" in d.find_element(By.TAG_NAME, "body").text
                      or "청구기호" in d.find_element(By.TAG_NAME, "body").text
        )
    except Exception as e:
        print(f"[대기 타임아웃] {e}")

    body_text = driver.find_element(By.TAG_NAME, "body").text
    print(f"\n[본문 일부 (처음 500자)]\n{body_text[:500]}")
    print(f"\n[청구기호 포함 여부]: {'청구기호' in body_text}")
    print(f"[검색결과 없음 여부]: {'검색결과가 없습니다' in body_text}")

    clean_title  = re.sub(r"[().'?!:,&]", "", title).replace(" ", "").lower()
    clean_author = clean_author_name(author) if author else ""
    print(f"\n[정제된 제목]: '{clean_title}'")
    print(f"[정제된 저자]: '{clean_author}'")

    if "청구기호" in body_text:
        parts = body_text.split("청구기호")
        print(f"\n[청구기호 분할 개수]: {len(parts)-1}개")
        for i in range(len(parts) - 1):
            part_text_clean = re.sub(r"[().'?!:,&]", "", parts[i]).replace(" ", "").lower()
            print(f"\n  --- [{i+1}번째 항목] ---")
            print(f"  원본(앞부분): {parts[i][-100:].strip()}")
            print(f"  청구기호값:  {parts[i+1].strip().split(chr(10))[0]}")
            print(f"  제목 포함?: {clean_title in part_text_clean} (찾는값='{clean_title}')")
            if clean_author:
                print(f"  저자 포함?: {clean_author in part_text_clean} (찾는값='{clean_author}')")

def debug_incheon(driver, title, author, lib_prefix):
    mnidx    = "456" if lib_prefix == "cni" else "414"
    lib_code = "MD"  if lib_prefix == "cni" else "ME"
    keyword  = f"{title} {author}".strip()
    url = (f"https://www.incheonlib.go.kr/{lib_prefix}/sch/bsch/list.do"
           f"?searchKeyword={urllib.parse.quote(keyword)}&mnidx={mnidx}&searchLibMngCd={lib_code}")

    print(f"\n[URL] {url}")
    driver.get(url)

    try:
        WebDriverWait(driver, 10).until(
            lambda d: "검색결과가 없습니다" in d.find_element(By.TAG_NAME, "body").text
                      or "청구기호" in d.find_element(By.TAG_NAME, "body").text
        )
    except Exception as e:
        print(f"[대기 타임아웃] {e}")

    body_text = driver.find_element(By.TAG_NAME, "body").text
    print(f"\n[본문 일부]\n{body_text[:500]}")

    clean_title  = re.sub(r"[().'?!:,&]", "", title).replace(" ", "").lower()
    clean_author = clean_author_name(author) if author else ""
    lib_name_check = "청라국제" if lib_prefix == "cni" else "청라호수"
    print(f"\n[정제된 제목]: '{clean_title}'")
    print(f"[정제된 저자]: '{clean_author}'")
    print(f"[도서관 체크키]: '{lib_name_check}'")

    items = driver.find_elements(By.CSS_SELECTOR, "ul.prgcontent")
    print(f"\n[검색 결과 카드 수]: {len(items)}개")
    for i, item in enumerate(items):
        try:
            title_elem  = item.find_element(By.CSS_SELECTOR, ".title")
            title_text  = re.sub(r"[().'?!:,&]", "", title_elem.text).replace(" ", "").lower()
            pginfo_lis  = item.find_elements(By.CSS_SELECTOR, "ul.pginfo li")
            lib_name_val, shelf_name_val, call_no, website_author = "", "", "", ""
            try:
                name_elem = item.find_element(By.CSS_SELECTOR, ".name")
                website_author = name_elem.text
            except Exception:
                pass
            for li in pginfo_lis:
                t = li.text
                if t.startswith("도서관"):      lib_name_val   = t.replace("도서관","").strip()
                elif t.startswith("자료실"):    shelf_name_val = t.replace("자료실","").strip()
                elif t.startswith("청구기호"):   call_no        = t.replace("청구기호","").strip()
                elif t.startswith("저자"):      website_author = t.replace("저자","").strip()
            lib_matched = (lib_name_check in lib_name_val) or (lib_name_check in shelf_name_val)
            print(f"\n  [{i+1}] 제목원본={title_elem.text[:30]!r}")
            print(f"       정제제목={title_text[:30]!r}")
            print(f"       도서관={lib_name_val!r} | 자료실={shelf_name_val!r} | 청구기호={call_no!r}")
            print(f"       저자={website_author!r}")
            print(f"       제목매칭={clean_title in title_text} | 도서관매칭={lib_matched}")
        except Exception as e:
            print(f"  [{i+1}] 파싱 오류: {e}")

def debug_seogu(driver, title, author):
    url = "https://lib.ice.go.kr/seogu/intro/search/indexDetail.do?menu_idx=296"
    print(f"\n[URL] {url}")
    driver.get(url)
    try:
        title_box = WebDriverWait(driver, 10).until(EC.presence_of_element_located((By.ID, "title")))
        title_box.clear()
        title_box.send_keys(title)
        if author:
            author_box = driver.find_element(By.ID, "author")
            author_box.clear()
            author_box.send_keys(author)
        search_btn = driver.find_element(By.ID, "do-search")
        driver.execute_script("arguments[0].click();", search_btn)
        WebDriverWait(driver, 10).until(
            lambda d: "검색결과가 없습니다" in d.find_element(By.TAG_NAME, "body").text
                      or "청구기호" in d.find_element(By.TAG_NAME, "body").text
        )
    except Exception as e:
        print(f"[오류] {e}")
    body_text = driver.find_element(By.TAG_NAME, "body").text
    print(f"\n[본문 일부]\n{body_text[:500]}")
    clean_title  = re.sub(r"[().'?!:,&]", "", title).replace(" ", "").lower()
    clean_author = clean_author_name(author) if author else ""
    print(f"\n[정제된 제목]: '{clean_title}'")
    print(f"[정제된 저자]: '{clean_author}'")

if __name__ == "__main__":
    print("=" * 60)
    print(f"디버그 대상: [{TEST_LIB}] '{TEST_TITLE}' / '{TEST_AUTHOR}'")
    print(f"Headless: {USE_HEADLESS}")
    print("=" * 60)

    driver = make_driver(headless=USE_HEADLESS)
    try:
        if TEST_LIB in ("songlim", "erum", "dream"):
            debug_donggu(driver, TEST_TITLE, TEST_AUTHOR, TEST_LIB)
        elif TEST_LIB in ("cni", "cnl"):
            debug_incheon(driver, TEST_TITLE, TEST_AUTHOR, TEST_LIB)
        elif TEST_LIB == "seogu":
            debug_seogu(driver, TEST_TITLE, TEST_AUTHOR)
        else:
            print(f"[미지원] TEST_LIB='{TEST_LIB}'")
    finally:
        input("\n[완료] 엔터를 누르면 브라우저를 닫습니다...")
        driver.quit()
