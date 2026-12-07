from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager
import urllib.parse
import re


# --- 작가명 정제 헬퍼 함수 ---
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


def dismiss_active_alert(driver):
    """현재 브라우저에 활성화된 alert가 있다면 닫고 텍스트를 반환합니다."""
    try:
        alert = driver.switch_to.alert
        text = alert.text
        alert.accept()
        return text
    except Exception:
        return None


# --- 셀레니움 검색 함수들 ---
def search_incheon_lib(driver, title, author, lib_prefix):
    mnidx = "456" if lib_prefix == "cni" else "414"
    lib_code = "MD" if lib_prefix == "cni" else "ME"
    keyword = title.strip()
    url = f"https://www.incheonlib.go.kr/{lib_prefix}/sch/bsch/list.do?searchKeyword={urllib.parse.quote(keyword)}&mnidx={mnidx}&searchLibMngCd={lib_code}"
    
    max_retries = 2
    for attempt in range(max_retries + 1):
        try:
            dismiss_active_alert(driver)
            driver.get(url)

            # 페이지 진입 직후 팝업된 알림창이 있는지 확인 및 닫기
            alert_text = dismiss_active_alert(driver)
            if alert_text and ("통신" in alert_text or "서버" in alert_text or "다시 시도" in alert_text):
                if attempt < max_retries:
                    time.sleep(1.5)
                    continue

            WebDriverWait(driver, 6).until(
                lambda d: "검색결과가 없습니다" in d.find_element(By.TAG_NAME, "body").text or "청구기호" in d.find_element(By.TAG_NAME, "body").text
            )

            # 서버 통신 에러 문구가 페이지 본문에 표시된 경우 재시도
            try:
                body_text = driver.find_element(By.TAG_NAME, "body").text
                if "검색 서버와의 통신에 실패" in body_text and attempt < max_retries:
                    time.sleep(1.5)
                    continue
            except Exception:
                pass

            clean_title = re.sub(r"[().'?!:,&]", "", title).replace(" ", "").lower()
            clean_author = clean_author_name(author) if author else ""
            lib_name_check = "청라국제" if lib_prefix == "cni" else "청라호수"

            items = driver.find_elements(By.CSS_SELECTOR, "ul.prgcontent")
            if not items:
                return "X"

            matching_call_nos = []
            has_title_match = False
            has_author_mismatch = False

            for item in items:
                try:
                    title_elem = item.find_element(By.CSS_SELECTOR, ".title")
                    title_text = re.sub(r"[().'?!:,&]", "", title_elem.text).replace(" ", "").lower()

                    pginfo_lis = item.find_elements(By.CSS_SELECTOR, "ul.pginfo li")
                    lib_name = ""
                    shelf_name = ""
                    call_no = ""
                    website_author = ""

                    try:
                        name_elem = item.find_element(By.CSS_SELECTOR, ".name")
                        website_author = name_elem.text
                    except Exception:
                        pass

                    for li in pginfo_lis:
                        text = li.text
                        if text.startswith("도서관"):
                            lib_name = text.replace("도서관", "").strip()
                        elif text.startswith("자료실"):
                            shelf_name = text.replace("자료실", "").strip()
                        elif text.startswith("청구기호"):
                            call_no = text.replace("청구기호", "").strip()
                        elif text.startswith("저자"):
                            website_author = text.replace("저자", "").strip()

                    # 제목과 해당 도서관 지점명(도서관 또는 자료실)이 일치하는 결과만 추출
                    lib_matched = (lib_name_check in lib_name) or (lib_name_check in shelf_name)
                    if clean_title in title_text and lib_matched:
                        has_title_match = True
                        if clean_author:
                            clean_web_author = clean_author_name(website_author)
                            if clean_author in clean_web_author or clean_web_author in clean_author:
                                call_no_cleaned = call_no.replace(":", "").replace("]", "").strip()
                                if call_no_cleaned and call_no_cleaned not in matching_call_nos:
                                    matching_call_nos.append(call_no_cleaned)
                            else:
                                has_author_mismatch = True
                        else:
                            call_no_cleaned = call_no.replace(":", "").replace("]", "").strip()
                            if call_no_cleaned and call_no_cleaned not in matching_call_nos:
                                matching_call_nos.append(call_no_cleaned)
                except Exception:
                    continue

            if matching_call_nos:
                return ", ".join(matching_call_nos)

            if has_author_mismatch and has_title_match:
                return "저자불일치"
            return "X"

        except Exception:
            alert_text = dismiss_active_alert(driver)
            if alert_text and ("통신" in alert_text or "서버" in alert_text or "다시 시도" in alert_text) and attempt < max_retries:
                time.sleep(1.5)
                continue
            if attempt < max_retries:
                time.sleep(1.2)
                continue
            return "X"

    return "X"


def search_donggu_lib(driver, title, author, lib_prefix):
    keyword = title.strip()
    code_map = {"songlim": "MA", "erum": "MG", "dream": "MI"}
    manage_code = code_map.get(lib_prefix, "MA")
    url = f"https://lib.jemulpo.go.kr/libsearch/book/bookSearchList.do?MANAGE_CODE={manage_code}&keyword={urllib.parse.quote(keyword)}"
    
    max_retries = 2
    for attempt in range(max_retries + 1):
        try:
            dismiss_active_alert(driver)
            driver.get(url)
            dismiss_active_alert(driver)

            WebDriverWait(driver, 6).until(
                lambda d: "검색결과가 없습니다" in d.find_element(By.TAG_NAME, "body").text or "청구기호" in d.find_element(By.TAG_NAME, "body").text
            )
            body_text = driver.find_element(By.TAG_NAME, "body").text
            if "청구기호" in body_text:
                parts = body_text.split("청구기호")
                clean_title = re.sub(r"[().'?!:,&]", "", title).replace(" ", "").lower()
                clean_author = clean_author_name(author) if author else ""

                matching_call_nos = []
                has_title_match = False
                has_author_mismatch = False

                for i in range(len(parts) - 1):
                    part_text_clean = re.sub(r"[().'?!:,&]", "", parts[i]).replace(" ", "").lower()
                    if clean_title in part_text_clean:
                        has_title_match = True
                        if clean_author:
                            if clean_author in part_text_clean:
                                call_no_cleaned = parts[i+1].strip().split("\n")[0].replace(":", "").replace("]", "").strip()
                                if call_no_cleaned and call_no_cleaned not in matching_call_nos:
                                    matching_call_nos.append(call_no_cleaned)
                            else:
                                has_author_mismatch = True
                        else:
                            call_no_cleaned = parts[i+1].strip().split("\n")[0].replace(":", "").replace("]", "").strip()
                            if call_no_cleaned and call_no_cleaned not in matching_call_nos:
                                matching_call_nos.append(call_no_cleaned)

                if matching_call_nos:
                    return ", ".join(matching_call_nos)

                if has_author_mismatch and has_title_match:
                    return "저자불일치"
                return "X"
            return "X"
        except Exception:
            dismiss_active_alert(driver)
            if attempt < max_retries:
                time.sleep(1.2)
                continue
            return "X"

    return "X"


def search_seogu_lib(driver, title, author):
    url = "https://lib.ice.go.kr/seogu/intro/search/indexDetail.do?menu_idx=296"
    
    max_retries = 2
    for attempt in range(max_retries + 1):
        try:
            dismiss_active_alert(driver)
            driver.get(url)
            dismiss_active_alert(driver)

            title_box = WebDriverWait(driver, 6).until(
                EC.presence_of_element_located((By.ID, "title"))
            )
            title_box.clear()
            title_box.send_keys(title)

            if author:
                author_box = driver.find_element(By.ID, "author")
                author_box.clear()
                author_box.send_keys(author)

            search_btn = driver.find_element(By.ID, "do-search")
            driver.execute_script("arguments[0].click();", search_btn)

            WebDriverWait(driver, 6).until(
                lambda d: "검색결과가 없습니다" in d.find_element(By.TAG_NAME, "body").text or "청구기호" in d.find_element(By.TAG_NAME, "body").text
            )
            body_text = driver.find_element(By.TAG_NAME, "body").text
            if "청구기호" in body_text:
                parts = body_text.split("청구기호")
                clean_title = re.sub(r"[().'?!:,&]", "", title).replace(" ", "").lower()
                clean_author = clean_author_name(author) if author else ""

                matching_call_nos = []
                has_title_match = False
                has_author_mismatch = False

                for i in range(len(parts) - 1):
                    part_text_clean = re.sub(r"[().'?!:,&]", "", parts[i]).replace(" ", "").lower()
                    if clean_title in part_text_clean:
                        has_title_match = True
                        if clean_author:
                            if clean_author in part_text_clean:
                                call_no_cleaned = parts[i+1].strip().split("\n")[0].replace(":", "").replace("]", "").strip()
                                if call_no_cleaned and call_no_cleaned not in matching_call_nos:
                                    matching_call_nos.append(call_no_cleaned)
                            else:
                                has_author_mismatch = True
                        else:
                            call_no_cleaned = parts[i+1].strip().split("\n")[0].replace(":", "").replace("]", "").strip()
                            if call_no_cleaned and call_no_cleaned not in matching_call_nos:
                                matching_call_nos.append(call_no_cleaned)

                if matching_call_nos:
                    return ", ".join(matching_call_nos)

                if has_author_mismatch and has_title_match:
                    return "저자불일치"
                return "X"
            return "X"
        except Exception:
            dismiss_active_alert(driver)
            if attempt < max_retries:
                time.sleep(1.2)
                continue
            return "X"

    return "X"


def search_haewon_school(driver, title, author):
    keyword = title.strip()
    url = f"https://read365.edunet.net/PureScreen/SchoolSearch?schoolName=%EC%9D%B8%EC%B2%9C%ED%95%B4%EC%9B%90%EC%B4%88%EB%93%B1%ED%95%99%EA%B5%90&provCode=E10&neisCode=E100002070"
    
    max_retries = 2
    for attempt in range(max_retries + 1):
        try:
            dismiss_active_alert(driver)
            driver.get(url)
            dismiss_active_alert(driver)

            search_box = WebDriverWait(driver, 6).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, "input[type='text']"))
            )
            search_box.clear()
            search_box.send_keys(keyword)
            search_box.send_keys("\n")

            WebDriverWait(driver, 6).until(
                lambda d: "검색결과가 없습니다" in d.find_element(By.TAG_NAME, "body").text or "청구기호" in d.find_element(By.TAG_NAME, "body").text
            )
            body_text = driver.find_element(By.TAG_NAME, "body").text
            if "청구기호" in body_text:
                parts = body_text.split("청구기호")
                clean_title = re.sub(r"[().'?!:,&]", "", title).replace(" ", "").lower()
                clean_author = clean_author_name(author) if author else ""

                matching_call_nos = []
                has_title_match = False
                has_author_mismatch = False

                for i in range(len(parts) - 1):
                    part_text_clean = re.sub(r"[().'?!:,&]", "", parts[i]).replace(" ", "").lower()
                    if clean_title in part_text_clean:
                        has_title_match = True
                        if clean_author:
                            if clean_author in part_text_clean:
                                val = parts[i+1].strip().split("\n")[0].replace(":", "").replace("]", "").strip()
                                if "소장처" in val: val = val.split("소장처")[0].strip()
                                if "도서관" in val: val = val.split("도서관")[0].strip()
                                if "등록번호" in val: val = val.split("등록번호")[0].strip()
                                if val and val not in matching_call_nos:
                                    matching_call_nos.append(val)
                            else:
                                has_author_mismatch = True
                        else:
                            val = parts[i+1].strip().split("\n")[0].replace(":", "").replace("]", "").strip()
                            if "소장처" in val: val = val.split("소장처")[0].strip()
                            if "도서관" in val: val = val.split("도서관")[0].strip()
                            if "등록번호" in val: val = val.split("등록번호")[0].strip()
                            if val and val not in matching_call_nos:
                                matching_call_nos.append(val)

                if matching_call_nos:
                    return ", ".join(matching_call_nos)

                if has_author_mismatch and has_title_match:
                    return "저자불일치"
                return "X"
            return "X"
        except Exception:
            dismiss_active_alert(driver)
            if attempt < max_retries:
                time.sleep(1.2)
                continue
            return "X"

    return "X"


LIB_KEYWORDS = {
    "청라호수도서관": ["청라호수", "호수"],
    "청라국제도서관": ["청라국제", "국제"],
    "해원초등학교": ["해원초", "해원"],
    "인천서구도서관": ["서구"],
    "동구 송림도서관": ["송림"],
    "동구 이룸청소년도서관": ["이룸"],
    "꿈드림어린이영어도서관": ["꿈드림"]
}

LIBRARY_MAP = {
    "청라호수도서관": lambda d, t, a: search_incheon_lib(d, t, a, "cnl"),
    "청라국제도서관": lambda d, t, a: search_incheon_lib(d, t, a, "cni"),
    "해원초등학교": lambda d, t, a: search_haewon_school(d, t, a),
    "인천서구도서관": lambda d, t, a: search_seogu_lib(d, t, a),
    "동구 송림도서관": lambda d, t, a: search_donggu_lib(d, t, a, "songlim"),
    "동구 이룸청소년도서관": lambda d, t, a: search_donggu_lib(d, t, a, "erum"),
    "꿈드림어린이영어도서관": lambda d, t, a: search_donggu_lib(d, t, a, "dream")
}


def create_driver():
    """헤드리스 Chrome 드라이버 생성"""
    options = Options()
    options.add_argument('--headless')
    options.add_argument('--no-sandbox')
    options.add_argument('--disable-dev-shm-usage')
    options.add_argument('--disable-gpu')
    options.add_argument('--window-size=1920,1080')
    options.add_argument('--blink-settings=imagesEnabled=false')
    options.set_capability('unhandledPromptBehavior', 'accept')
    return webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)
