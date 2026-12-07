import gspread
from oauth2client.service_account import ServiceAccountCredentials
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager
import time
import os
import urllib.parse

# --- 구글 시트 API 설정 ---
def setup_gspread():
    scope = [
        "https://spreadsheets.google.com/feeds",
        "https://www.googleapis.com/auth/spreadsheets",
        "https://www.googleapis.com/auth/drive.file",
        "https://www.googleapis.com/auth/drive"
    ]
    if not os.path.exists("credentials.json"):
        print("오류: credentials.json 파일을 찾을 수 없습니다.")
        return None
        
    creds = ServiceAccountCredentials.from_json_keyfile_name("credentials.json", scope)
    client = gspread.authorize(creds)
    return client

# --- 셀레니움 크롬 설정 ---
def setup_driver():
    options = webdriver.ChromeOptions()
    options.add_argument('--headless') # 창 없이 백그라운드로 실행
    options.add_argument('--no-sandbox')
    options.add_argument('--disable-dev-shm-usage')
    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)
    return driver

# --- 도서관 검색 함수들 (이전과 동일) ---
def search_incheon_lib(driver, keyword, lib_prefix):
    lib_code = "MD" if lib_prefix == "cni" else "ME"
    url = f"https://www.incheonlib.go.kr/{lib_prefix}/sch/bsch/list.do?searchKeyword={urllib.parse.quote(keyword)}&searchLibMngCd={lib_code}"
    driver.get(url)
    try:
        WebDriverWait(driver, 5).until(EC.presence_of_element_located((By.CLASS_NAME, "result_list")))
        items = driver.find_elements(By.CLASS_NAME, "result_list")
        if not items: return "X"
        text = items[0].text
        if "청구기호" in text:
            parts = text.split("청구기호")
            if len(parts) > 1:
                call_num_part = parts[1].split("\n")[0]
                return call_num_part.replace(":", "").strip()
        return "X"
    except: return "X"


def search_donggu_lib(driver, keyword, lib_prefix):
    url = f"https://lib.icdonggu.go.kr/{lib_prefix}/search/list.do?searchKeyword={urllib.parse.quote(keyword)}"
    driver.get(url)
    try:
        time.sleep(2)
        body_text = driver.find_element(By.TAG_NAME, "body").text
        if "검색결과가 없습니다" in body_text: return "X"
        if "청구기호" in body_text:
            parts = body_text.split("청구기호")
            if len(parts) > 1:
                call_num_part = parts[1].split("\n")[0]
                return call_num_part.replace(":", "").replace("]", "").strip()
        return "X"
    except: return "X"

def search_seogu_lib(driver, keyword):
    url = f"https://lib.ice.go.kr/seogu/intro/search/index.do?menu_idx=295&searchKeyword={urllib.parse.quote(keyword)}"
    driver.get(url)
    try:
        time.sleep(2)
        body_text = driver.find_element(By.TAG_NAME, "body").text
        if "검색결과가 없습니다" in body_text: return "X"
        if "청구기호" in body_text:
            parts = body_text.split("청구기호")
            if len(parts) > 1:
                call_num_part = parts[1].split("\n")[0]
                return call_num_part.replace(":", "").strip()
        return "X"
    except: return "X"

def search_haewon_school(driver, keyword):
    url = f"https://read365.edunet.net/PureScreen/SchoolSearch?schoolName=%EC%9D%B8%EC%B2%9C%ED%95%B4%EC%9B%90%EC%B4%88%EB%93%B1%ED%95%99%EA%B5%90&provCode=E10&neisCode=E100002070"
    driver.get(url)
    try:
        time.sleep(2)
        search_box = driver.find_element(By.CSS_SELECTOR, "input[type='text']")
        search_box.clear()
        search_box.send_keys(keyword)
        search_box.send_keys("\n") # Enter키
        time.sleep(2)
        body_text = driver.find_element(By.TAG_NAME, "body").text
        if "검색결과가 없습니다" in body_text: return "X"
        if "청구기호" in body_text:
            parts = body_text.split("청구기호")
            if len(parts) > 1:
                call_num_part = parts[1].split("\n")[0]
                return call_num_part.replace(":", "").strip()
        return "X"
    except: return "X"

# --- 메인 처리 로직 ---
def process_english_books(driver, gc):
    print("\n[영어책 시트 처리 시작]")
    try:
        sheet = gc.open_by_key("1bCn09J4DEZyiHpN2D1uP5qONBzSMwIPZ6oCGxZcxVII").worksheet("Sheet1")
    except Exception as e:
        print("영어책 시트 접근 권한이 없거나 찾을 수 없습니다. 서비스 계정을 시트에 공유했는지 확인해주세요.")
        return

    # 헤더 작성
    sheet.update_cell(1, 10, "꿈드림어린이영어도서관") # J열
    sheet.update_cell(1, 11, "청라호수도서관")       # K열
    sheet.update_cell(1, 12, "청라국제도서관")       # L열
    
    titles = sheet.col_values(1) # A열 (1번 인덱스)
    
    for row_idx, title in enumerate(titles, start=1):
        if row_idx == 1 or not title.strip(): # 1행은 헤더이거나 비어있으면 건너뜀
            continue
            
        print(f"[{row_idx}행] 검색 중 [영어책]: {title}")
        
        # 꿈드림 도서관 (J열 - 10)
        dream_call = search_donggu_lib(driver, title, "dream")
        sheet.update_cell(row_idx, 10, dream_call)
        
        # 청라호수 도서관 (K열 - 11)
        hosu_call = search_incheon_lib(driver, title, "cnl")
        sheet.update_cell(row_idx, 11, hosu_call)
        
        # 청라국제 도서관 (L열 - 12)
        gukje_call = search_incheon_lib(driver, title, "cni")
        sheet.update_cell(row_idx, 12, gukje_call)

def process_korean_books(driver, gc):
    print("\n[한글책 시트 처리 시작]")
    try:
        sheet = gc.open_by_key("10ud84RTQ2eLkgK9MblCtDpSrHqq61MCTzjr6PscVWyk").worksheet("Weekly JK5")
    except Exception as e:
        print("한글책 시트 접근 권한이 없거나 찾을 수 없습니다. 서비스 계정을 시트에 공유했는지 확인해주세요.")
        return

    # 헤더 덮어쓰기 여부 방지 (사용자가 이미 지정했을 수 있음)
    titles = sheet.col_values(1) # A열 (1번)
    
    for row_idx, title in enumerate(titles, start=1):
        if row_idx == 1 or not title.strip():
            continue
            
        print(f"[{row_idx}행] 검색 중 [한글책]: {title}")
        
        # 청라호수 (G열 - 7)
        sheet.update_cell(row_idx, 7, search_incheon_lib(driver, title, "cnl"))
        # 청라국제 (H열 - 8)
        sheet.update_cell(row_idx, 8, search_incheon_lib(driver, title, "cni"))
        # 해원초 (I열 - 9)
        sheet.update_cell(row_idx, 9, search_haewon_school(driver, title))
        # 서구도서관 (J열 - 10)
        sheet.update_cell(row_idx, 10, search_seogu_lib(driver, title))


if __name__ == "__main__":
    print("=== 도서관 청구기호 자동화 프로그램 (구글 시트 연동) ===")
    
    # 1. 구글 시트 연결
    print("구글 시트에 연결 중입니다...")
    gc = setup_gspread()
    if not gc:
        exit(1)
    print("구글 시트 연결 성공!")

    # 2. 크롬 드라이버 설정
    print("크롬 브라우저를 설정 중입니다...")
    try:
        driver = setup_driver()
        print("브라우저 설정 완료!\n")
        
        process_english_books(driver, gc)
        print("-" * 30)
        process_korean_books(driver, gc)
        
    except Exception as e:
        print(f"\n실행 중 오류가 발생했습니다: {e}")
    finally:
        if 'driver' in locals():
            driver.quit()
            
    print("\n모든 작업이 종료되었습니다. 구글 시트를 확인해보세요!")
