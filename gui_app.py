import tkinter as tk
from tkinter import ttk, messagebox, filedialog, simpledialog
import threading
import queue
import openpyxl
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager
import time
import os
import urllib.parse
import sys
from datetime import datetime
import sv_ttk
import re
GSHEETS_ERROR = ""
try:
    import gsheets as _gsheets
    GSHEETS_AVAILABLE = True
except Exception as _err:
    _gsheets = None
    GSHEETS_AVAILABLE = False
    GSHEETS_ERROR = str(_err)

# --- 작가명 정제 헬퍼 함수 ---
def clean_author_name(name):
    if not name:
        return ""
    # 특수문자 및 공백 제거
    name = re.sub(r"[().'?!:,&]", "", name).replace(" ", "").lower()
    # 공통 한국어 작가 접미사 제거 (긴 것부터 순서대로 매칭하여 그리디 매칭 오류 방지)
    suffixes = ["지음", "저자", "저", "글", "그림", "편저", "역", "옮김", "글그림", "쓰고그림"]
    suffixes.sort(key=len, reverse=True)
    for suffix in suffixes:
        if name.endswith(suffix):
            name = name[:-len(suffix)]
            break
    return name

def is_loaned(val) -> bool:
    """대출 상태(True, 대출중 등) 여부 확인하여 검색 제외 대상인지 판별"""
    if val is None:
        return False
    if isinstance(val, bool):
        return val
    s = str(val).strip().upper()
    return s in ["TRUE", "T", "1", "Y", "대출", "대출중", "대출완료", "O"]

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
    # cni는 456, cnl은 414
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

# --- GUI 애플리케이션 클래스 ---
class LibraryApp:
    def __init__(self, root):
        self.root = root
        self.root.title("도서관 청구기호 자동 검색 시스템 (Local & Google Sheets)")
        self.root.geometry("1300x800")
        self.root.resizable(True, True)
        
        # 데이터 저장소
        self.filepath = ""
        self.wb = None
        self.current_worksheet = None
        self.library_vars = {}
        self.library_combos = {}
        self.library_clean_vars = {}
        self.library_labels = {}
        self.library_status_labels = {}
        self.library_states = {name: "idle" for name in LIBRARY_MAP.keys()}
        self.stats_cards_ui = []
        self.stop_requested = False
        # 구글 드라이브 관련
        self.file_source = "local"   # "local" or "gdrive"
        self.gdrive_sheet_id = ""
        self.gdrive_sheet_name = ""
        self.gdrive_headers = []
        self.gdrive_files = []       # 드라이브 파일 목록 [{'id': ..., 'name': ...}]
        
        # 스레드 안전한 UI 큐
        self.ui_queue = queue.Queue()
        self._process_ui_queue()

        self.create_widgets()
        self.update_theme_colors()

    def run_on_ui_thread(self, fn, *args, **kwargs):
        """보조 스레드에서 안전하게 UI 함수를 메인 스레드에서 실행하도록 큐에 전달"""
        self.ui_queue.put((fn, args, kwargs))

    def _process_ui_queue(self):
        """메인 스레드에서 주기적으로 큐의 작업을 실행 (스레드 안전성 보장)"""
        try:
            while not self.ui_queue.empty():
                fn, args, kwargs = self.ui_queue.get_nowait()
                fn(*args, **kwargs)
        except Exception:
            pass
        finally:
            try:
                self.root.after(50, self._process_ui_queue)
            except Exception:
                pass

    def log(self, message, newline=True):
        self.run_on_ui_thread(self._do_log, message, newline)

    def _do_log(self, message, newline=True):
        self.log_text.config(state=tk.NORMAL)
        current_yview = self.log_text.yview()
        # 마우스 스크롤 위치가 하단 근처일 때만 자동 갱신
        is_at_bottom = current_yview[1] >= 0.99 or current_yview[1] == 1.0
        suffix = "\n" if newline else ""
        self.log_text.insert(tk.END, str(message) + suffix)
        if is_at_bottom:
            self.log_text.see(tk.END)
        self.log_text.config(state=tk.DISABLED)

    def get_color(self, name):
        theme = sv_ttk.get_theme()
        colors = {
            "green": {"light": "#2e7d32", "dark": "#81c784"},
            "red": {"light": "#c62828", "dark": "#e57373"},
            "blue": {"light": "#1565c0", "dark": "#64b5f6"},
            "neutral": {"light": "#37474f", "dark": "#cfd8dc"},
            "log_bg": {"light": "#f8f9fa", "dark": "#1e1e1e"},
            "log_fg": {"light": "#212529", "dark": "#d4d4d4"},
            "card_bg": {"light": "#e9ecef", "dark": "#2d2d2d"},
        }
        return colors.get(name, {}).get(theme, "#000000")

    def set_library_status(self, lib_name, status):
        self.library_states[lib_name] = status
        status_info = {
            "idle": ("● 대기중", "neutral"),
            "searching": ("● 검색중", "blue"),
            "completed": ("● 완료", "green")
        }
        text, color_name = status_info.get(status, ("● 대기중", "neutral"))
        label = self.library_status_labels[lib_name]
        
        style = ttk.Style()
        bg_color = style.lookup("TFrame", "background")
        if not bg_color:
            bg_color = "#fafafa" if sv_ttk.get_theme() == "light" else "#1c1c1c"
            
        label.config(text=text, fg=self.get_color(color_name), bg=bg_color)

    def update_current_stat(self, current_num, total_num, title):
        self.stat_current.set(f"{current_num} / {total_num}")
        self.stat_curr_title.set(title)

    def toggle_theme(self):
        current_theme = sv_ttk.get_theme()
        if current_theme == "light":
            sv_ttk.set_theme("dark")
            self.btn_theme.config(text="☀️ 라이트 모드")
        else:
            sv_ttk.set_theme("light")
            self.btn_theme.config(text="🌙 다크 모드")
        self.update_theme_colors()

    def update_theme_colors(self):
        theme = sv_ttk.get_theme()
        
        # 로그창 색상 갱신
        self.log_text.config(bg=self.get_color("log_bg"), fg=self.get_color("log_fg"))
        
        # 스탯 카드 배경 및 전경색 갱신
        card_bg = self.get_color("card_bg")
        neutral_color = self.get_color("neutral")
        border_color = "#dee2e6" if theme == "light" else "#3e3e3e"
        
        for card, lbl_title, lbl_val in self.stats_cards_ui:
            card.config(bg=card_bg, highlightbackground=border_color, highlightcolor=border_color)
            lbl_title.config(bg=card_bg, fg=neutral_color)
            lbl_val.config(bg=card_bg)
            
        self.lbl_stat_total.config(fg=self.get_color("neutral"))
        self.lbl_stat_current.config(fg=self.get_color("blue"))
        self.lbl_stat_success.config(fg=self.get_color("green"))
        self.lbl_stat_failed.config(fg=self.get_color("red"))
        
        # 도서관 진행 상태 도트 색상 갱신
        for name in LIBRARY_MAP.keys():
            state = self.library_states.get(name, "idle")
            self.set_library_status(name, state)

    def create_widgets(self):
        # 전체 컨테이너
        main_container = ttk.Frame(self.root, padding=20)
        main_container.pack(fill="both", expand=True)
        
        # 폰트 설정
        title_font = ("Segoe UI", 11, "bold")
        
        # --- 상단 헤더 영역 ---
        header_frame = ttk.Frame(main_container)
        header_frame.pack(fill="x", pady=(0, 15))
        
        title_subframe = ttk.Frame(header_frame)
        title_subframe.pack(side="left")
        
        app_title = ttk.Label(title_subframe, text="📚 도서관 청구기호 자동 검색 시스템", font=("Segoe UI", 16, "bold"))
        app_title.pack(anchor="w")
        
        app_subtitle = ttk.Label(title_subframe, text="로컬 엑셀 파일(.xlsx) 및 Google 드라이브 스프레드시트를 읽어 청구기호를 자동으로 검색하고 기록합니다.", font=("Segoe UI", 9), foreground="gray")
        app_subtitle.pack(anchor="w", pady=(2, 0))
        
        self.btn_theme = ttk.Button(header_frame, text="🌙 다크 모드", command=self.toggle_theme)
        self.btn_theme.pack(side="right", anchor="center")
        
        # PanedWindow 적용 (좌우 분할)
        paned_window = ttk.PanedWindow(main_container, orient="horizontal")
        paned_window.pack(fill="both", expand=True)
        
        # 좌측 패널 래퍼
        left_wrapper = ttk.Frame(paned_window)
        left_panel = ttk.Frame(left_wrapper)
        left_panel.pack(fill="both", expand=True, padx=(0, 20))
        
        # 우측 패널
        right_panel = ttk.Frame(paned_window)
        
        # PanedWindow에 패널 추가 (비율 3:2)
        paned_window.add(left_wrapper, weight=3)
        paned_window.add(right_panel, weight=2)
        
        # --- 좌측 패널 구성 (Card-style LabelFrames) ---
        
        # 1. 파일 설정 카드
        file_card = ttk.Labelframe(left_panel, text=" 📂 파일 및 시트 설정 ", padding=10)
        file_card.pack(fill="x", pady=(0, 10))

        # ── 소스 선택 탭 (로컬 / 구글 드라이브) ──
        source_tab_frame = ttk.Frame(file_card)
        source_tab_frame.pack(fill="x", pady=(0, 8))

        self.source_var = tk.StringVar(value="local")

        self.radio_local = ttk.Radiobutton(
            source_tab_frame, text="💾 Local 파일 선택 (.xlsx)",
            variable=self.source_var, value="local",
            command=self._on_source_change)
        self.radio_local.pack(side="left", padx=(0, 16))

        self.radio_gdrive = ttk.Radiobutton(
            source_tab_frame, text="☁️ Google 드라이브 파일 선택 (Google Sheets)",
            variable=self.source_var, value="gdrive",
            command=self._on_source_change)
        self.radio_gdrive.pack(side="left")
        if not GSHEETS_AVAILABLE:
            self.radio_gdrive.config(state="disabled")
            ttk.Label(source_tab_frame, text="(gsheets.py 없음)",
                      font=("Segoe UI", 8), foreground="gray").pack(side="left", padx=4)

        # ── 소스 입력 영역 컨테이너 (로컬/드라이브 전환 시에도 작업할 시트 선택 위에 상시 위치) ──
        self.source_container = ttk.Frame(file_card)
        self.source_container.pack(fill="x", pady=(0, 8))

        # ── 로컬 파일 영역 ──
        self.frame_local = ttk.Frame(self.source_container)
        self.frame_local.pack(fill="x")

        ttk.Label(self.frame_local, text="엑셀 파일 선택 (.xlsx)",
                  font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 3))
        file_subframe = ttk.Frame(self.frame_local)
        file_subframe.pack(fill="x")

        self.entry_file = ttk.Entry(file_subframe, state="readonly")
        self.entry_file.pack(side="left", fill="x", expand=True, padx=(0, 10))

        self.btn_file = ttk.Button(file_subframe, text="찾아보기", command=self.select_file)
        self.btn_file.pack(side="right")

        # ── 구글 드라이브 영역 ──
        self.frame_gdrive = ttk.Frame(self.source_container)
        # 초기엔 숨김 (Local이 기본 활성화)

        # 1) 스프레드시트 URL / ID 직접 입력 행 (사용자 요청: 먼저 배치)
        ttk.Label(self.frame_gdrive, text="스프레드시트 URL / ID 직접 입력",
                  font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 3))
        gdrive_url_row = ttk.Frame(self.frame_gdrive)
        gdrive_url_row.pack(fill="x", pady=(0, 3))

        self.entry_gdrive_url = ttk.Entry(gdrive_url_row)
        self.entry_gdrive_url.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.entry_gdrive_url.insert(0, "https://docs.google.com/spreadsheets/d/...")
        self.entry_gdrive_url.config(foreground="gray")
        self.entry_gdrive_url.bind("<FocusIn>",  self._gdrive_url_focus_in)
        self.entry_gdrive_url.bind("<FocusOut>", self._gdrive_url_focus_out)
        self.entry_gdrive_url.bind("<Return>", lambda e: self.connect_gdrive())

        self.btn_gdrive_connect = ttk.Button(
            gdrive_url_row, text="연결", width=11, command=self.connect_gdrive)
        self.btn_gdrive_connect.pack(side="right")

        # 연결된 시트 표시 레이블
        self.lbl_gdrive_info = ttk.Label(
            self.frame_gdrive, text="", font=("Segoe UI", 8), foreground="gray")
        self.lbl_gdrive_info.pack(anchor="w", pady=(2, 2))

        # 서비스 계정 공유 안내 및 복사 행
        email_frame = ttk.Frame(self.frame_gdrive)
        email_frame.pack(fill="x", pady=(0, 6))
        service_email = _gsheets.get_service_account_email() if GSHEETS_AVAILABLE else ""
        ttk.Label(
            email_frame,
            text=f"💡 공유 계정: {service_email}",
            font=("Segoe UI", 8), foreground="#555555"
        ).pack(side="left")
        ttk.Button(
            email_frame,
            text="📋 이메일 복사",
            width=11,
            command=self.copy_service_account_email
        ).pack(side="right")

        # 2) Google 드라이브 파일 선택 행 (사용자 요청: URL 입력 다음 배치)
        ttk.Label(self.frame_gdrive, text="또는 Google 드라이브 파일 선택",
                  font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(2, 3))
        gdrive_file_row = ttk.Frame(self.frame_gdrive)
        gdrive_file_row.pack(fill="x", pady=(0, 4))

        self.combo_gdrive_file = ttk.Combobox(gdrive_file_row, state="readonly")
        self.combo_gdrive_file.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.combo_gdrive_file.bind("<<ComboboxSelected>>", self.on_gdrive_file_selected)

        self.btn_gdrive_refresh = ttk.Button(
            gdrive_file_row, text="🔄 새로고침", width=11, command=self.fetch_gdrive_files)
        self.btn_gdrive_refresh.pack(side="right")

        # ── 공통: 시트 / 열 선택 ──
        selectors_frame = ttk.Frame(file_card)
        selectors_frame.pack(fill="x", pady=(4, 0))

        for i in range(4):
            selectors_frame.columnconfigure(i, weight=1, uniform="equal_cols")

        # 1. 작업할 시트 선택
        sheet_frame = ttk.Frame(selectors_frame)
        # [핵심 수정 2] grid로 배치하며 sticky="ew"로 할당된 셀의 좌우(East-West)를 꽉 채웁니다.
        sheet_frame.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        ttk.Label(sheet_frame, text="작업할 시트(탭) 선택",
                  font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 3))
        # [핵심 수정 3] width=1을 지정해 콤보박스의 기본 최소 너비(보통 20글자)가 셀 너비를 밀어내지 않도록 합니다.
        self.combo_sheet = ttk.Combobox(sheet_frame, state="readonly", width=1)
        self.combo_sheet.pack(fill="x")
        self.combo_sheet.bind("<<ComboboxSelected>>", self.on_sheet_selected)

        # 2. 책 제목 열 선택
        col_frame = ttk.Frame(selectors_frame)
        col_frame.grid(row=0, column=1, sticky="ew", padx=4)
        ttk.Label(col_frame, text="책 제목 열 선택",
                  font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 3))
        self.combo_col = ttk.Combobox(col_frame, state="readonly", width=1)
        self.combo_col.pack(fill="x")

        # 3. 작가 열 선택
        author_frame = ttk.Frame(selectors_frame)
        author_frame.grid(row=0, column=2, sticky="ew", padx=4)
        ttk.Label(author_frame, text="작가 열 선택",
                  font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 3))
        self.combo_author = ttk.Combobox(author_frame, state="readonly", values=["선택"], width=1)
        self.combo_author.set("선택")
        self.combo_author.pack(fill="x")

        # 4. 대출 열 선택
        loan_frame = ttk.Frame(selectors_frame)
        loan_frame.grid(row=0, column=3, sticky="ew", padx=(4, 0))
        ttk.Label(loan_frame, text="대출 열(True시 제외)",
                  font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 3))
        self.combo_loan = ttk.Combobox(loan_frame, state="readonly", values=["선택"], width=1)
        self.combo_loan.set("선택")
        self.combo_loan.pack(fill="x")


        # -- 기존 소스 영역 20261118 --
        # sheet_frame = ttk.Frame(selectors_frame)
        # sheet_frame.pack(side="left", fill="x", expand=True, padx=(0, 5))
        # ttk.Label(sheet_frame, text="작업할 시트(탭) 선택",
        #           font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 3))
        # self.combo_sheet = ttk.Combobox(sheet_frame, state="readonly")
        # self.combo_sheet.pack(fill="x")
        # self.combo_sheet.bind("<<ComboboxSelected>>", self.on_sheet_selected)

        # col_frame = ttk.Frame(selectors_frame)
        # col_frame.pack(side="left", fill="x", expand=True, padx=4)
        # ttk.Label(col_frame, text="책 제목 열 선택",
        #           font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 3))
        # self.combo_col = ttk.Combobox(col_frame, state="readonly")
        # self.combo_col.pack(fill="x")

        # author_frame = ttk.Frame(selectors_frame)
        # author_frame.pack(side="left", fill="x", expand=True, padx=4)
        # ttk.Label(author_frame, text="작가 열 선택",
        #           font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 3))
        # self.combo_author = ttk.Combobox(author_frame, state="readonly", values=["선택"])
        # self.combo_author.set("선택")
        # self.combo_author.pack(fill="x")

        # loan_frame = ttk.Frame(selectors_frame)
        # loan_frame.pack(side="left", fill="x", expand=True, padx=(4, 0))
        # ttk.Label(loan_frame, text="대출 열(True시 제외)",
        #           font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 3))
        # self.combo_loan = ttk.Combobox(loan_frame, state="readonly", values=["선택"])
        # self.combo_loan.set("선택")
        # self.combo_loan.pack(fill="x")
        
        # 2. 도서관 설정 카드
        lib_card = ttk.Labelframe(left_panel, text=" 🏫 도서관 검색 및 결과 열 설정 ", padding=10)
        lib_card.pack(fill="x", pady=(0, 10))
        
        # 도서관 리스트 헤더
        header_subframe = ttk.Frame(lib_card)
        header_subframe.pack(fill="x", pady=(0, 3))
        ttk.Label(header_subframe, text="선택", font=("Segoe UI", 8, "bold"), width=4).pack(side="left")
        ttk.Label(header_subframe, text="도서관 이름", font=("Segoe UI", 8, "bold"), width=18).pack(side="left", padx=5)
        ttk.Label(header_subframe, text="결과를 저장할 열 지정", font=("Segoe UI", 8, "bold"), width=18).pack(side="left", padx=5)
        ttk.Label(header_subframe, text="텍스트 가공", font=("Segoe UI", 8, "bold"), width=12).pack(side="left", padx=5)
        ttk.Label(header_subframe, text="진행 상태", font=("Segoe UI", 8, "bold")).pack(side="left", padx=5)
        
        for lib_name in LIBRARY_MAP.keys():
            subframe = ttk.Frame(lib_card)
            subframe.pack(fill="x", pady=2)
            
            var = tk.BooleanVar(value=False)
            self.library_vars[lib_name] = var
            
            clean_var = tk.BooleanVar(value=False)
            self.library_clean_vars[lib_name] = clean_var
            
            def make_callback(name, v, cv):
                return lambda: cv.set(True) if (v.get() and name in ["청라호수도서관", "청라국제도서관"]) else None
                
            chk = ttk.Checkbutton(subframe, variable=var, width=4, command=make_callback(lib_name, var, clean_var))
            chk.pack(side="left")
            
            lib_label = ttk.Label(subframe, text=lib_name, anchor="w", width=18, font=("Segoe UI", 9, "bold"))
            lib_label.pack(side="left", padx=5)
            self.library_labels[lib_name] = lib_label
            
            combo = ttk.Combobox(subframe, state="readonly", width=16)
            combo.pack(side="left", padx=5)
            combo.set("빈 열 자동 추가")
            self.library_combos[lib_name] = combo
            
            clean_chk = ttk.Checkbutton(subframe, text="특수문자 제거", variable=clean_var)
            clean_chk.pack(side="left", padx=5)

            status_label = tk.Label(subframe, text="● 대기중", font=("Segoe UI", 9), anchor="w")
            status_label.pack(side="left", padx=5)
            self.library_status_labels[lib_name] = status_label

        # 3. 실행 제어 카드
        run_card = ttk.Labelframe(left_panel, text=" ⚙️ 실행 및 검색 모드 설정 ", padding=10)
        run_card.pack(fill="x", pady=(0, 10))
        
        run_content = ttk.Frame(run_card)
        run_content.pack(fill="x")
        
        # 모드 선택부 (왼쪽 배치)
        mode_frame = ttk.Frame(run_content)
        mode_frame.pack(side="left", padx=(0, 15))
        ttk.Label(mode_frame, text="검색 모드:", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 5))
        self.combo_mode = ttk.Combobox(mode_frame, values=["처음부터", "이어서", "오류재검색"], state="readonly", width=11)
        self.combo_mode.pack(side="left")
        self.combo_mode.set("처음부터")
        
        # 버튼부 (오른쪽 배치, 남은 공간 채움)
        self.btn_run = ttk.Button(run_content, text="검색 시작", command=self.start_search, style="Accent.TButton")
        self.btn_run.pack(side="left", fill="x", expand=True, padx=(0, 5), ipady=3)
        
        self.btn_stop = ttk.Button(run_content, text="검색 중지", command=self.stop_search, state=tk.DISABLED)
        self.btn_stop.pack(side="left", fill="x", expand=True, padx=(5, 0), ipady=3)
        

        # 1. 진행 통계 카드 영역
        stats_wrapper = ttk.Labelframe(left_panel, text=" 📊 실시간 진행 상황 및 통계 ", padding=15)
        stats_wrapper.pack(fill="x", pady=(0, 15))
        
        stats_grid = ttk.Frame(stats_wrapper)
        stats_grid.pack(fill="x")
        
        for c in range(4):
            stats_grid.columnconfigure(c, weight=1, uniform="equal")
            
        self.stats_cards_ui = []
        
        # Helper to create stats card
        def create_stat_card(parent, title, text_var, col_idx):
            card = tk.Frame(parent, bd=1, relief="solid", highlightthickness=0)
            card.grid(row=0, column=col_idx, padx=4, pady=4, sticky="nsew")
            
            lbl_title = tk.Label(card, text=title, font=("Segoe UI", 9), anchor="center")
            lbl_title.pack(fill="x", pady=(6, 2))
            
            lbl_val = tk.Label(card, textvariable=text_var, font=("Segoe UI", 16, "bold"), anchor="center")
            lbl_val.pack(fill="x", pady=(0, 6))
            
            self.stats_cards_ui.append((card, lbl_title, lbl_val))
            return lbl_val
            
        self.stat_total = tk.StringVar(value="-")
        self.stat_current = tk.StringVar(value="-")
        self.stat_success = tk.StringVar(value="0")
        self.stat_failed = tk.StringVar(value="0")
        self.stat_curr_title = tk.StringVar(value="대기 중")
        
        self.lbl_stat_total = create_stat_card(stats_grid, "전체 도서", self.stat_total, 0)
        self.lbl_stat_current = create_stat_card(stats_grid, "진행 번호", self.stat_current, 1)
        self.lbl_stat_success = create_stat_card(stats_grid, "성공 건수", self.stat_success, 2)
        self.lbl_stat_failed = create_stat_card(stats_grid, "실패 건수", self.stat_failed, 3)
        
        # 현재 검색 중인 책 표시
        curr_title_card = ttk.Frame(stats_wrapper, padding=8)
        curr_title_card.pack(fill="x", pady=(10, 0))
        ttk.Label(curr_title_card, text="현재 검색 중:", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 5))
        self.lbl_curr_title = ttk.Label(curr_title_card, textvariable=self.stat_curr_title, font=("Segoe UI", 9), anchor="w")
        self.lbl_curr_title.pack(side="left", fill="x", expand=True)

        # 하단 여백 채우기
        ttk.Frame(left_panel).pack(fill="y", expand=True)
        
        # --- 우측 패널 구성 ---
        


        # 2. 진행률 표시줄
        progress_wrapper = ttk.Frame(right_panel)
        progress_wrapper.pack(fill="x", pady=(0, 15))
        
        progress_title_frame = ttk.Frame(progress_wrapper)
        progress_title_frame.pack(fill="x", pady=(0, 5))
        
        ttk.Label(progress_title_frame, text="전체 진행률", font=("Segoe UI", 10, "bold")).pack(side="left")
        self.progress_percent_label = ttk.Label(progress_title_frame, text="0% (0/0)", font=("Segoe UI", 9))
        self.progress_percent_label.pack(side="right")
        
        self.progress = ttk.Progressbar(progress_wrapper, orient="horizontal", mode="determinate")
        self.progress.pack(fill="x")
        
        # 3. 로그 창
        log_wrapper = ttk.Labelframe(right_panel, text=" 📝 실행 로그 ", padding=15)
        log_wrapper.pack(fill="both", expand=True)
        
        log_frame = ttk.Frame(log_wrapper)
        log_frame.pack(fill="both", expand=True)
        
        scrollbar = ttk.Scrollbar(log_frame)
        scrollbar.pack(side="right", fill="y")
        
        self.log_text = tk.Text(log_frame, state=tk.DISABLED, relief="flat", padx=10, pady=10, font=("Segoe UI", 9), yscrollcommand=scrollbar.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        scrollbar.config(command=self.log_text.yview)
        
        self.log("프로그램이 시작되었습니다. 엑셀 파일을 선택해주세요.")

    # ── 소스 전환 ──────────────────────────────────────────────
    def _on_source_change(self):
        self.file_source = self.source_var.get()
        if self.file_source == "local":
            self.frame_gdrive.pack_forget()
            self.frame_local.pack(fill="x")
            self._reset_combos()
            if self.wb:
                self.combo_sheet['values'] = self.wb.sheetnames
                self.log("로컬 엑셀 파일 모드로 전환되었습니다.")
        else:
            self.frame_local.pack_forget()
            self.frame_gdrive.pack(fill="x")
            self._reset_combos()
            self.log("Google 드라이브 모드로 전환되었습니다.")
            if not self.gdrive_files:
                self.fetch_gdrive_files()

    def _gdrive_url_focus_in(self, event):
        if self.entry_gdrive_url.cget('foreground') == 'gray':
            self.entry_gdrive_url.delete(0, tk.END)
            self.entry_gdrive_url.config(foreground='')

    def _gdrive_url_focus_out(self, event):
        if not self.entry_gdrive_url.get().strip():
            self.entry_gdrive_url.insert(0, "https://docs.google.com/spreadsheets/d/...")
            self.entry_gdrive_url.config(foreground='gray')

    def _reset_combos(self):
        self.combo_sheet.set(''); self.combo_sheet['values'] = []
        self.combo_col.set('');   self.combo_col['values'] = []
        self.combo_author.set('선택'); self.combo_author['values'] = ['선택']
        self.combo_loan.set('선택');   self.combo_loan['values'] = ['선택']
        for combo in self.library_combos.values():
            combo['values'] = []; combo.set("빈 열 자동 추가")

    # ── 로컬 파일 선택 ─────────────────────────────────────────
    def select_file(self):
        filepath = filedialog.askopenfilename(
            title="엑셀 파일 선택",
            filetypes=(("Excel files", "*.xlsx"), ("All files", "*.*"))
        )
        if filepath:
            self.filepath = filepath
            self.entry_file.config(state=tk.NORMAL)
            self.entry_file.delete(0, tk.END)
            self.entry_file.insert(0, filepath)
            self.entry_file.config(state="readonly")

            self.log(f"파일을 불러옵니다: {os.path.basename(filepath)}")
            try:
                self.wb = openpyxl.load_workbook(filepath)
                self._reset_combos()
                self.combo_sheet['values'] = self.wb.sheetnames
                if self.wb.sheetnames:
                    self.combo_sheet.set(self.wb.sheetnames[0])
                    self.on_sheet_selected(None)
                self.log("시트 목록을 성공적으로 불러왔습니다.")
            except Exception as e:
                self.log(f"파일 열기 오류: {e}")

    # ── 구글 드라이브 파일 목록 가져오기 ──────────────────────────
    def fetch_gdrive_files(self):
        if not GSHEETS_AVAILABLE:
            messagebox.showerror("오류", "gsheets.py 모듈을 찾을 수 없습니다.")
            return

        self.btn_gdrive_refresh.config(state="disabled")
        self.lbl_gdrive_info.config(text="Google 드라이브 파일 목록을 불러오는 중...", foreground="gray")
        self.log("Google 드라이브 스프레드시트 목록을 불러옵니다...")

        def _fetch():
            try:
                files = _gsheets.list_drive_spreadsheets()
                self.run_on_ui_thread(self._on_gdrive_files_loaded, files)
            except Exception as e:
                self.run_on_ui_thread(self._on_gdrive_files_error, str(e))

        threading.Thread(target=_fetch, daemon=True).start()

    def _on_gdrive_files_loaded(self, files):
        self.btn_gdrive_refresh.config(state="normal")
        self.gdrive_files = files
        if not files:
            self.combo_gdrive_file.config(values=["(공유된 스프레드시트 없음)"])
            self.combo_gdrive_file.set("(공유된 스프레드시트 없음)")
            self.lbl_gdrive_info.config(
                text="드라이브에 공유된 스프레드시트가 없습니다. URL을 직접 입력하세요.", foreground="orange")
            self.log("드라이브에 공유된 스프레드시트가 없습니다. URL 직접 입력을 이용해주세요.")
            return

        file_names = [f["name"] for f in files]
        self.combo_gdrive_file.config(values=file_names)
        self.combo_gdrive_file.set(file_names[0])
        self.lbl_gdrive_info.config(
            text=f"드라이브 파일 {len(files)}개 검색됨. 목록에서 선택하거나 URL을 입력하세요.", foreground="gray")
        self.log(f"Google 드라이브 파일 {len(files)}개를 성공적으로 불러왔습니다.")
        # 첫 번째 파일 자동 선택 및 연결
        self.on_gdrive_file_selected(None, is_auto=True)

    def _on_gdrive_files_error(self, err_msg):
        self.btn_gdrive_refresh.config(state="normal")
        self.lbl_gdrive_info.config(text=f"드라이브 파일 목록 로드 실패: {err_msg}", foreground="red")
        self.log(f"드라이브 파일 목록 로드 오류: {err_msg}")

    def on_gdrive_file_selected(self, event, is_auto=False):
        idx = self.combo_gdrive_file.current()
        if idx >= 0 and idx < len(self.gdrive_files):
            selected_file = self.gdrive_files[idx]
            sheet_id = selected_file["id"]
            file_name = selected_file["name"]
            self.entry_gdrive_url.delete(0, tk.END)
            self.entry_gdrive_url.insert(0, f"https://docs.google.com/spreadsheets/d/{sheet_id}")
            self.entry_gdrive_url.config(foreground="")
            self.log(f"드라이브 파일 선택: {file_name}")
            self.connect_gdrive(sheet_id=sheet_id, file_name=file_name, is_auto=is_auto)

    # ── 구글 드라이브 연결 ──────────────────────────────────────
    def connect_gdrive(self, sheet_id=None, file_name=None, is_auto=False):
        if not GSHEETS_AVAILABLE:
            if not is_auto:
                messagebox.showerror("오류", "gsheets.py 모듈을 찾을 수 없습니다.")
            return

        target_id = sheet_id
        if not target_id:
            url_text = self.entry_gdrive_url.get().strip()
            if not url_text or url_text.startswith("https://docs.google.com/spreadsheets/d/..."):
                if not is_auto:
                    messagebox.showwarning("경고", "드라이브 파일을 선택하거나 스프레드시트 URL/ID를 입력해주세요.")
                return
            target_id = _gsheets.extract_spreadsheet_id(url_text)

        self.btn_gdrive_connect.config(state="disabled", text="연결 중...")
        disp_name = file_name if file_name else (target_id[:20] + "..." if len(target_id) > 20 else target_id)
        self.lbl_gdrive_info.config(text=f"'{disp_name}' 연결 중...", foreground="gray")
        self.log(f"Google Sheets 연결 중... ({disp_name})")

        def _connect():
            try:
                sid = target_id
                sheets = _gsheets.get_sheet_names(sid)
                self.gdrive_sheet_id = sid
                self.run_on_ui_thread(self._on_gdrive_connected, sid, sheets, file_name)
            except Exception as e:
                self.run_on_ui_thread(self._on_gdrive_error, str(e), is_auto)

        threading.Thread(target=_connect, daemon=True).start()

    def _on_gdrive_connected(self, sheet_id, sheets, file_name=None):
        self.gdrive_sheet_id = sheet_id
        self._reset_combos()
        self.combo_sheet['values'] = sheets
        disp_title = file_name if file_name else (sheet_id[:16] + "..." if len(sheet_id) > 16 else sheet_id)
        self.lbl_gdrive_info.config(
            text=f"✔ 연결됨: {disp_title}  |  시트 {len(sheets)}개", foreground="green")
        self.btn_gdrive_connect.config(state="normal", text="연결")
        self.log(f"Google Sheets 연결 완료: '{disp_title}' (시트 {len(sheets)}개)")

        # 시트가 있으면 첫 번째 시트 자동 선택 및 헤더 로딩
        if sheets:
            self.combo_sheet.set(sheets[0])
            self.on_sheet_selected(None)

    def copy_service_account_email(self):
        email = _gsheets.get_service_account_email() if GSHEETS_AVAILABLE else ""
        if email:
            try:
                self.root.clipboard_clear()
                self.root.clipboard_append(email)
            except Exception:
                pass
            messagebox.showinfo(
                "클립보드 복사 완료",
                f"서비스 계정 이메일이 클립보드에 복사되었습니다!\n\n"
                f"{email}\n\n"
                "[구글 시트 공유 추가 방법]\n"
                "1. 구글 스프레드시트 우측 상단 [공유] 버튼 클릭\n"
                "2. 사용자 추가 입력란에 붙여넣기 (Ctrl + V)\n"
                "3. 권한을 '편집자'로 설정 후 [전송/완료] 클릭"
            )

    def _on_gdrive_error(self, msg, is_auto=False):
        self.btn_gdrive_connect.config(state="normal", text="연결")
        if "The caller does not have permission" in msg or "403" in msg:
            email = _gsheets.get_service_account_email() if GSHEETS_AVAILABLE else ""
            self.lbl_gdrive_info.config(
                text="⚠ 권한 없음 (403): 구글 시트에 서비스 계정 이메일을 '편집자'로 공유해주세요.",
                foreground="red"
            )
            self.log("\n[오류] 구글 시트 접근 권한이 없습니다 (403 Permission Denied).")
            self.log(f"[안내] 구글 시트 우측 상단 [공유]에서 아래 이메일을 '편집자'로 추가해주세요:")
            self.log(f"       👉 {email}\n")
            if not is_auto:
                # 클립보드에 이메일 자동 복사
                try:
                    self.root.clipboard_clear()
                    self.root.clipboard_append(email)
                except Exception:
                    pass
                help_text = (
                    "구글 스프레드시트 접근 권한이 없습니다 (403 Permission Denied).\n\n"
                    "공유받으신 파일은 아직 프로그램의 서비스 계정에 공유되지 않았습니다.\n"
                    "아래 서비스 계정 이메일을 해당 구글 시트에 '편집자'로 추가해주세요!\n\n"
                    f"📋 서비스 계정 이메일 (클립보드에 자동 복사됨):\n{email}\n\n"
                    "[공유 추가 방법]\n"
                    "1. 구글 스프레드시트 우측 상단 [공유] 버튼 클릭\n"
                    f"2. 사용자 추가 입력란에 붙여넣기 (Ctrl + V)\n"
                    "3. 권한을 '편집자'로 설정 후 [전송/완료] 클릭\n\n"
                    "※ 또는 시트를 [파일] -> [다운로드] -> [Microsoft Excel (.xlsx)]로 저장하여\n"
                    "'Local 파일 선택' 모드로 바로 사용하실 수도 있습니다."
                )
                messagebox.showerror("구글 시트 공유 권한 필요 (이메일 복사됨)", help_text)
        else:
            self.lbl_gdrive_info.config(text=f"연결 실패: {msg}", foreground="red")
            self.log(f"Google Sheets 연결 오류: {msg}")
            if not is_auto:
                messagebox.showerror("연결 오류", msg)

    # ── 공통: 시트 선택 이벤트 ─────────────────────────────────
    def on_sheet_selected(self, event):
        sheet_title = self.combo_sheet.get()
        if not sheet_title:
            return
        self.log(f"시트 선택됨: {sheet_title}")

        if self.file_source == "local":
            self._load_headers_local(sheet_title)
        else:
            self.gdrive_sheet_name = sheet_title
            self._load_headers_gdrive(sheet_title)

    def _load_headers_local(self, sheet_title):
        self.current_worksheet = self.wb[sheet_title]
        try:
            headers = []
            for cell in self.current_worksheet[1]:
                val = str(cell.value).strip() if cell.value is not None else ""
                headers.append(val)
            while headers and headers[-1] == "":
                headers.pop()
            if not headers:
                self.log("경고: 첫 번째 줄에 데이터가 없습니다."); return
            self._apply_headers(headers)
            self.log("열 정보 로딩 완료.")
        except Exception as e:
            self.log(f"열 정보 불러오기 오류: {e}")

    def _load_headers_gdrive(self, sheet_title):
        self.log("Google Sheets 헤더 불러오는 중...")
        def _fetch():
            try:
                headers = _gsheets.get_headers(self.gdrive_sheet_id, sheet_title)
                self.run_on_ui_thread(self._on_gdrive_headers, headers)
            except Exception as e:
                self.log(f"헤더 불러오기 오류: {e}")
        threading.Thread(target=_fetch, daemon=True).start()

    def _on_gdrive_headers(self, headers):
        if not headers:
            self.log("경고: 첫 번째 줄에 데이터가 없습니다."); return
        self.gdrive_headers = list(headers)
        self._apply_headers(headers)
        self.log("열 정보 로딩 완료.")

    def _apply_headers(self, headers):
        """헤더 목록으로 콤보박스를 채우고 자동 매핑 수행 (로컬/구글 공통)"""
        cols = []
        for i, h in enumerate(headers):
            col_letter = openpyxl.utils.get_column_letter(i + 1)
            cols.append(f"{col_letter}열: {h}")

        self.combo_col.config(values=cols)
        self.combo_author.config(values=["선택"] + cols)
        self.combo_author.set('선택')
        self.combo_loan.config(values=["선택"] + cols)
        self.combo_loan.set('선택')
        for combo in self.library_combos.values():
            combo.config(values=cols)
            combo.set("빈 열 자동 추가")

        # 책제목 / 작가 / 대출 자동 매핑
        for col_str in cols:
            if "열: " in col_str:
                header_name = col_str.split("열: ", 1)[1].strip()
                if "제목" in header_name or "책제목" in header_name:
                    self.combo_col.set(col_str)
                elif any(kw in header_name for kw in ["작가", "저자", "글", "author"]):
                    self.combo_author.set(col_str)
                elif any(kw in header_name for kw in ["대출", "대출여부", "대출상태", "loan"]):
                    self.combo_loan.set(col_str)

        # 도서관 열 자동 매핑
        for lib_name, combo in self.library_combos.items():
            keywords = LIB_KEYWORDS.get(lib_name, [])
            for col_str in cols:
                if "열: " in col_str:
                    header_name = col_str.split("열: ", 1)[1].strip()
                    if any(kw in header_name for kw in keywords):
                        combo.set(col_str)
                        break

    def stop_search(self):
        self.stop_requested = True
        self.log("\n[중지 요청] 검색 중지 요청을 받았습니다. 현재 행까지만 검색하고 진행된 결과를 안전하게 저장한 뒤 종료합니다...")
        self.btn_stop.config(state=tk.DISABLED)

    def start_search(self):
        # ── 유효성 검사: 로컬 모드
        if self.file_source == "local":
            if not self.filepath or not self.wb:
                messagebox.showwarning("경고", "엑셀 파일을 먼저 선택해주세요.")
                return
            if not self.current_worksheet:
                messagebox.showwarning("경고", "작업할 시트를 선택해주세요.")
                return
        # ── 유효성 검사: 구글 드라이브 모드
        else:
            if not self.gdrive_sheet_id:
                messagebox.showwarning("경고", "Google 드라이브 파일을 먼저 선택하거나 연결해주세요.")
                return
            if not self.gdrive_sheet_name:
                messagebox.showwarning("경고", "작업할 시트를 선택해주세요.")
                return

        col_str = self.combo_col.get()
        if not col_str:
            messagebox.showwarning("경고", "책 제목이 있는 열을 선택해주세요.")
            return

        selected_libs = [name for name, var in self.library_vars.items() if var.get()]
        if not selected_libs:
            messagebox.showwarning("경고", "조회할 도서관을 하나 이상 선택해주세요.")
            return

        col_letter_part = col_str.split("열:")[0].strip()
        col_num = openpyxl.utils.column_index_from_string(col_letter_part)

        # 작가 열 선택 확인
        author_str = self.combo_author.get()
        author_col_num = None
        if author_str and "열:" in author_str:
            author_letter_part = author_str.split("열:")[0].strip()
            author_col_num = openpyxl.utils.column_index_from_string(author_letter_part)

        # 대출 열 선택 확인 (True일 경우 검색 제외)
        loan_str = self.combo_loan.get()
        loan_col_num = None
        if loan_str and "열:" in loan_str:
            loan_letter_part = loan_str.split("열:")[0].strip()
            loan_col_num = openpyxl.utils.column_index_from_string(loan_letter_part)

        self.stop_requested = False
        self.btn_run.config(state=tk.DISABLED)
        self.btn_stop.config(state=tk.NORMAL)

        # 도서관 진행 상태 초기화
        for name in LIBRARY_MAP.keys():
            self.set_library_status(name, "idle")

        threading.Thread(
            target=self.run_automation,
            args=(col_num, author_col_num, loan_col_num, selected_libs),
            daemon=True).start()

    def run_automation(self, title_col_num, author_col_num, loan_col_num, selected_libs):
        if self.file_source == "local":
            self._run_automation_local(title_col_num, author_col_num, loan_col_num, selected_libs)
        else:
            self._run_automation_gdrive(title_col_num, author_col_num, loan_col_num, selected_libs)

    def _init_stats_ui(self, total_searches):
        self.stat_total.set(str(total_searches))
        self.stat_current.set(f"0 / {total_searches}")
        self.stat_success.set("0")
        self.stat_failed.set("0")
        self.stat_curr_title.set("대기 중")
        self.progress.config(maximum=total_searches, value=0)
        self.progress_percent_label.config(text=f"0% (0/{total_searches})")

    def _update_progress_ui(self, curr, total, title, success_cnt, failed_cnt):
        self.stat_current.set(f"{curr} / {total}")
        self.stat_curr_title.set(title[:40] + "..." if len(title) > 40 else title)
        self.stat_success.set(str(success_cnt))
        self.stat_failed.set(str(failed_cnt))
        pct = int(curr / total * 100) if total > 0 else 0
        self.progress.config(value=curr)
        self.progress_percent_label.config(text=f"{pct}% ({curr}/{total})")

    def _set_buttons_running(self, running: bool):
        if running:
            self.btn_run.config(state=tk.DISABLED)
            self.btn_stop.config(state=tk.NORMAL)
        else:
            self.btn_run.config(state=tk.NORMAL)
            self.btn_stop.config(state=tk.DISABLED)


    # ── 로컬 파일 자동화 실행 ─────────────────────────────────────
    def _run_automation_local(self, title_col_num, author_col_num, loan_col_num, selected_libs):
        driver = None
        search_mode = self.combo_mode.get()
        self.log(f"\n[로컬 파일 모드] {search_mode} 모드로 시작합니다.")
        
        try:
            self.log("\n크롬 브라우저를 백그라운드에서 엽니다...")
            options = Options()
            options.add_argument('--headless')
            options.add_argument('--no-sandbox')
            options.add_argument('--disable-dev-shm-usage')
            options.add_argument('--disable-gpu')
            options.add_argument('--window-size=1920,1080')
            options.add_argument('--blink-settings=imagesEnabled=false')
            options.set_capability('unhandledPromptBehavior', 'accept')
            driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)
            
            self.log("데이터 처리를 시작합니다...")
            
            # 헤더 인덱스 찾기 및 생성
            headers = []
            for cell in self.current_worksheet[1]:
                val = str(cell.value).strip() if cell.value is not None else ""
                headers.append(val)
            while headers and headers[-1] == "":
                headers.pop()
                
            lib_col_indices = {}
            
            for lib_name in selected_libs:
                selected_col_str = self.library_combos[lib_name].get()
                if selected_col_str and "열:" in selected_col_str:
                    col_letter = selected_col_str.split("열:")[0].strip()
                    lib_col_indices[lib_name] = openpyxl.utils.column_index_from_string(col_letter)
                else:
                    header_name = f"{lib_name}_청구기호"
                    if header_name in headers:
                        lib_col_indices[lib_name] = headers.index(header_name) + 1
                    else:
                        new_idx = len(headers) + 1
                        self.current_worksheet.cell(row=1, column=new_idx, value=header_name)
                        headers.append(header_name)
                        lib_col_indices[lib_name] = new_idx

            max_row = self.current_worksheet.max_row
            
            # 검색 태스크 생성
            search_tasks = []
            skipped_loan_count = 0
            for lib_name in selected_libs:
                col_idx = lib_col_indices[lib_name]
                search_func = LIBRARY_MAP[lib_name]
                
                for row_idx in range(2, max_row + 1):
                    if self.current_worksheet.row_dimensions[row_idx].hidden:
                        continue
                        
                    title_cell = self.current_worksheet.cell(row=row_idx, column=title_col_num)
                    title = str(title_cell.value) if title_cell.value else ""
                    if not title.strip() or title == "None":
                        continue

                    # 대출 열 확인 (True 또는 대출중인 도서는 검색 제외)
                    if loan_col_num:
                        loan_val = self.current_worksheet.cell(row=row_idx, column=loan_col_num).value
                        if is_loaned(loan_val):
                            skipped_loan_count += 1
                            continue
                    
                    author = ""
                    if author_col_num:
                        author_cell = self.current_worksheet.cell(row=row_idx, column=author_col_num)
                        author = str(author_cell.value) if author_cell.value else ""
                        if author == "None":
                            author = ""
                        
                    existing_val = self.current_worksheet.cell(row=row_idx, column=col_idx).value
                    existing_str = str(existing_val).strip() if existing_val is not None else ""
                    
                    should_skip = False
                    if search_mode == "이어서":
                        if existing_str != "" and existing_str.upper() != "NONE":
                            should_skip = True
                    elif search_mode == "오류재검색":
                        is_error = False
                        if "X" in existing_str.upper() or "없음" in existing_str or "오류" in existing_str or "저자불일치" in existing_str:
                            is_error = True
                        if not is_error:
                            should_skip = True
                            
                    if not should_skip:
                        search_title = title
                        if self.library_clean_vars[lib_name].get():
                            search_title = re.sub(r"[().'?!:,&]", "", title)
                        search_tasks.append((lib_name, row_idx, search_title, author, col_idx, search_func))
            
            total_searches = len(search_tasks)
            self.run_on_ui_thread(self._init_stats_ui, total_searches)
            
            success_cnt = 0
            failed_cnt = 0
            stop_aborted = False
            current_lib = None
            
            if total_searches == 0:
                self.log("\n[안내] 검색 조건에 해당하는 도서가 없습니다. 작업을 종료합니다.")
            else:
                loan_msg = f" (대출 True로 {skipped_loan_count}건 제외됨)" if skipped_loan_count > 0 else ""
                self.log(f"\n총 {total_searches}건의 도서 검색을 시작합니다.{loan_msg}\n")
                for idx, task in enumerate(search_tasks):
                    if self.stop_requested:
                        stop_aborted = True
                        break
                        
                    lib_name, row_idx, search_title, search_author, col_idx, search_func = task
                    
                    # 도서관별 진행상태 업데이트
                    if lib_name != current_lib:
                        if current_lib is not None:
                            self.run_on_ui_thread(self.set_library_status, current_lib, "completed")
                        current_lib = lib_name
                        self.run_on_ui_thread(self.set_library_status, lib_name, "searching")
                        
                    clean_lib_name = lib_name.replace("도서관", "").strip()
                    disp_author = f" ({search_author})" if search_author else ""
                    self.log(f" - [{clean_lib_name}] [{row_idx}행] : {search_title[:20]}{disp_author}... ", newline=False)
                    try:
                        result = search_func(driver, search_title, search_author)
                    except Exception as s_err:
                        dismiss_active_alert(driver)
                        self.log(f"[검색 오류: {s_err}] ", newline=False)
                        result = "X"
                    self.log(result)
                    self.current_worksheet.cell(row=row_idx, column=col_idx, value=result)
                    
                    # 성공/실패 카운터 업데이트
                    if result != "X" and result != "저자불일치":
                        success_cnt += 1
                    else:
                        failed_cnt += 1

                    # 진행률 및 통계 업데이트
                    self.run_on_ui_thread(self._update_progress_ui, idx + 1, total_searches, search_title, success_cnt, failed_cnt)
                    
                    # 도서관 서버 과부하 및 통신 오류 방지 딜레이
                    time.sleep(0.3)
                    
                # 마지막 진행 도서관 완료 처리
                if current_lib is not None and not stop_aborted:
                    self.run_on_ui_thread(self.set_library_status, current_lib, "completed")
            
            if stop_aborted:
                self.log("\n[중지 완료] 사용자의 중지 요청으로 인해 현재까지 검색된 데이터만 저장합니다.")
                if current_lib is not None:
                    self.run_on_ui_thread(self.set_library_status, current_lib, "idle")
            else:
                self.log(f"\n모든 검색 작업이 성공적으로 수행되었습니다.")
            
            # 저장
            dir_name = os.path.dirname(self.filepath)
            base_name = os.path.basename(self.filepath)
            date_str = datetime.now().strftime("%y%m%d")
            new_filename_base = f"[완료_{date_str}]_{base_name}"
            base_name_without_ext, ext = os.path.splitext(new_filename_base)
            
            save_path = os.path.join(dir_name, new_filename_base)
            final_filename = new_filename_base
            suffix = 1
            
            while True:
                if os.path.exists(save_path):
                    final_filename = f"{base_name_without_ext}_{suffix}{ext}"
                    save_path = os.path.join(dir_name, final_filename)
                    suffix += 1
                    continue
                try:
                    self.wb.save(save_path)
                    break
                except PermissionError:
                    final_filename = f"{base_name_without_ext}_{suffix}{ext}"
                    save_path = os.path.join(dir_name, final_filename)
                    suffix += 1
            
            self.log(f"\n성공적으로 완료되었습니다!")
            self.log(f"결과 저장 위치: {save_path}")
            
            if stop_aborted:
                self.run_on_ui_thread(messagebox.showinfo, "중지 완료", f"사용자 요청으로 검색이 중지되었습니다.\n현재까지의 결과가 저장되었습니다.\n결과 파일: {final_filename}")
            else:
                self.run_on_ui_thread(messagebox.showinfo, "완료", f"모든 작업이 완료되었습니다!\n결과 파일: {final_filename}")
  
        except Exception as e:
            self.log(f"\n오류 발생: {str(e)}")
            self.run_on_ui_thread(messagebox.showerror, "오류", f"작업 중 오류가 발생했습니다: {e}")
        finally:
            if driver:
                try:
                    driver.quit()
                except Exception:
                    pass
            self.run_on_ui_thread(self._set_buttons_running, False)

    # ── 구글 드라이브(Google Sheets) 자동화 실행 ──────────────────
    def _run_automation_gdrive(self, title_col_num, author_col_num, loan_col_num, selected_libs):
        driver = None
        writer_thread = None
        write_queue = queue.Queue()
        write_stop_event = threading.Event()
        search_mode = self.combo_mode.get()
        sheet_id = self.gdrive_sheet_id
        sheet_name = self.gdrive_sheet_name
        self.log(f"\n[Google 드라이브 모드] '{sheet_name}' 시트 검색을 시작합니다. (모드: {search_mode})")

        try:
            self.log("\n크롬 브라우저를 백그라운드에서 엽니다...")
            options = Options()
            options.add_argument('--headless')
            options.add_argument('--no-sandbox')
            options.add_argument('--disable-dev-shm-usage')
            options.add_argument('--disable-gpu')
            options.add_argument('--window-size=1920,1080')
            options.add_argument('--blink-settings=imagesEnabled=false')
            options.set_capability('unhandledPromptBehavior', 'accept')
            driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)
            self.log("브라우저 준비 완료.")

            self.log(f"Google Sheets에서 '{sheet_name}' 전체 데이터를 불러오는 중...")
            all_rows = _gsheets.get_all_rows(sheet_id, sheet_name)
            if not all_rows:
                self.log("[오류] 시트에 데이터가 없습니다.")
                self.run_on_ui_thread(messagebox.showwarning, "안내", "선택된 시트에 데이터가 없습니다.")
                return

            headers = list(all_rows[0]) if all_rows else []
            while len(headers) < title_col_num:
                headers.append("")

            # 도서관별 결과 열 인덱스 (1-based) 확정
            lib_col_indices = {}
            for lib_name in selected_libs:
                selected_col_str = self.library_combos[lib_name].get()
                if selected_col_str and "열:" in selected_col_str:
                    col_letter = selected_col_str.split("열:")[0].strip()
                    lib_col_indices[lib_name] = openpyxl.utils.column_index_from_string(col_letter)
                else:
                    header_name = f"{lib_name}_청구기호"
                    col_idx = _gsheets.ensure_header_column(
                        sheet_id, sheet_name, headers, header_name)
                    lib_col_indices[lib_name] = col_idx

            # 검색 태스크 생성
            search_tasks = []
            skipped_loan_count = 0
            for lib_name in selected_libs:
                col_idx = lib_col_indices[lib_name]
                search_func = LIBRARY_MAP[lib_name]
                use_clean = self.library_clean_vars[lib_name].get()

                for row_idx, row in enumerate(all_rows[1:], start=2):
                    # 제목 추출
                    title_val = row[title_col_num - 1] if len(row) >= title_col_num else ""
                    title = str(title_val).strip() if title_val else ""
                    if not title or title.lower() == "none":
                        continue

                    # 대출 열 확인 (True 또는 대출중인 도서는 검색 제외)
                    if loan_col_num:
                        loan_val = row[loan_col_num - 1] if len(row) >= loan_col_num else None
                        if is_loaned(loan_val):
                            skipped_loan_count += 1
                            continue

                    # 작가 추출
                    author = ""
                    if author_col_num:
                        author_val = row[author_col_num - 1] if len(row) >= author_col_num else ""
                        author = str(author_val).strip() if author_val else ""
                        if author.lower() == "none":
                            author = ""

                    # 기존 결과값 확인
                    existing_val = ""
                    if len(row) >= col_idx:
                        existing_val = str(row[col_idx - 1]).strip() if row[col_idx - 1] is not None else ""

                    should_skip = False
                    if search_mode == "이어서":
                        if existing_val and existing_val.upper() != "NONE":
                            should_skip = True
                    elif search_mode == "오류재검색":
                        is_error = any(kw in existing_val.upper() for kw in ["X", "없음", "오류", "저자불일치"])
                        if not is_error:
                            should_skip = True

                    if not should_skip:
                        search_title = re.sub(r"[().'?!:,&]", "", title) if use_clean else title
                        search_tasks.append((lib_name, row_idx, search_title, author, col_idx, search_func))

            total_searches = len(search_tasks)
            self.run_on_ui_thread(self._init_stats_ui, total_searches)

            success_cnt = 0
            failed_cnt = 0
            stop_aborted = False
            current_lib = None

            if total_searches == 0:
                self.log("\n[안내] 검색 조건에 해당하는 도서가 없습니다. 작업을 종료합니다.")
            else:
                loan_msg = f" (대출 True로 {skipped_loan_count}건 제외됨)" if skipped_loan_count > 0 else ""
                self.log(f"총 {total_searches}건의 도서 검색을 시작합니다.{loan_msg} 결과는 백그라운드에서 Google Sheets에 고속 일괄 반영됩니다.\n")

                # ── 백그라운드 구글 시트 비동기 일괄 저장 워커 시작 ──
                write_errors = []

                def _gdrive_writer_worker():
                    buffer = []
                    last_flush = time.time()
                    while not write_stop_event.is_set() or not write_queue.empty():
                        try:
                            item = write_queue.get(timeout=0.3)
                            if item is not None:
                                buffer.append(item)
                            write_queue.task_done()
                        except queue.Empty:
                            pass

                        now = time.time()
                        if buffer and (len(buffer) >= 5 or (now - last_flush) >= 1.5 or (write_stop_event.is_set() and write_queue.empty())):
                            try:
                                _gsheets.write_cells_batch(sheet_id, sheet_name, buffer)
                            except Exception as b_err:
                                write_errors.append(str(b_err))
                                for r_idx, c_idx, val in buffer:
                                    try:
                                        _gsheets.write_cell(sheet_id, sheet_name, r_idx, c_idx, val)
                                    except Exception:
                                        pass
                            buffer.clear()
                            last_flush = now

                    # 종료 전 최종 잔여 버퍼 플러시
                    if buffer:
                        try:
                            _gsheets.write_cells_batch(sheet_id, sheet_name, buffer)
                        except Exception as b_err:
                            write_errors.append(str(b_err))
                            for r_idx, c_idx, val in buffer:
                                try:
                                    _gsheets.write_cell(sheet_id, sheet_name, r_idx, c_idx, val)
                                except Exception:
                                    pass
                        buffer.clear()

                writer_thread = threading.Thread(target=_gdrive_writer_worker, daemon=True)
                writer_thread.start()

                for idx, task in enumerate(search_tasks):
                    if self.stop_requested:
                        stop_aborted = True
                        break

                    lib_name, row_idx, search_title, search_author, col_idx, search_func = task

                    # 도서관별 진행상태 업데이트
                    if lib_name != current_lib:
                        if current_lib is not None:
                            self.run_on_ui_thread(self.set_library_status, current_lib, "completed")
                        current_lib = lib_name
                        self.run_on_ui_thread(self.set_library_status, lib_name, "searching")

                    clean_lib_name = lib_name.replace("도서관", "").strip()
                    disp_author = f" ({search_author})" if search_author else ""
                    self.log(f" - [{clean_lib_name}] [{row_idx}행] : {search_title[:20]}{disp_author}... ", newline=False)
                    try:
                        result = search_func(driver, search_title, search_author)
                    except Exception as s_err:
                        dismiss_active_alert(driver)
                        self.log(f"[검색 오류: {s_err}] ", newline=False)
                        result = "X"
                    self.log(result)

                    # 구글 시트에 비동기 실시간 저장 (지연 시간 0초)
                    write_queue.put((row_idx, col_idx, result))

                    # 성공/실패 카운터 업데이트
                    if result != "X" and result != "저자불일치":
                        success_cnt += 1
                    else:
                        failed_cnt += 1

                    # 진행률 및 통계 업데이트
                    self.run_on_ui_thread(self._update_progress_ui, idx + 1, total_searches, search_title, success_cnt, failed_cnt)

                    # 도서관 서버 과부하 및 통신 오류 방지 딜레이
                    time.sleep(0.3)

                # 마지막 진행 도서관 완료 처리
                if current_lib is not None and not stop_aborted:
                    self.run_on_ui_thread(self.set_library_status, current_lib, "completed")

                # 백그라운드 시트 저장 작업 완료 대기
                if writer_thread and writer_thread.is_alive():
                    self.log("\nGoogle Sheets에 남아있는 변경사항을 최종 반영하는 중...")
                    write_stop_event.set()
                    write_queue.put(None)
                    writer_thread.join(timeout=15.0)
                    if write_errors:
                        self.log(f"   ⚠ [시트 저장 중 일부 오류 발생] {write_errors[-1]}")

            if stop_aborted:
                self.log("\n[중지 완료] 사용자의 중지 요청으로 인해 작업이 중지되었습니다.")
                self.log("현재까지의 검색 결과가 Google Sheets에 안전하게 실시간 저장되었습니다.")
                if current_lib is not None:
                    self.run_on_ui_thread(self.set_library_status, current_lib, "idle")
                self.run_on_ui_thread(messagebox.showinfo, "중지 완료", "사용자 요청으로 검색이 중지되었습니다.\n현재까지의 결과가 Google Sheets에 안전하게 저장되었습니다.")
            else:
                self.log(f"\n모든 검색 작업이 성공적으로 완료되었습니다!")
                self.log(f"총 {total_searches}건 중 성공: {success_cnt}건, 실패: {failed_cnt}건")
                self.log(f"결과가 Google Sheets '{sheet_name}' 시트에 모두 저장되었습니다.")
                self.run_on_ui_thread(messagebox.showinfo, "완료", f"모든 작업이 완료되었습니다!\n\n성공: {success_cnt}건 / 실패: {failed_cnt}건\n결과가 Google Sheets에 실시간으로 반영되었습니다.")

        except Exception as e:
            self.log(f"\n[오류 발생] {str(e)}")
            self.run_on_ui_thread(messagebox.showerror, "오류", f"Google Sheets 작업 중 오류가 발생했습니다:\n{e}")
        finally:
            if writer_thread and writer_thread.is_alive():
                write_stop_event.set()
                write_queue.put(None)
                try:
                    writer_thread.join(timeout=5.0)
                except Exception:
                    pass
            if driver:
                try:
                    driver.quit()
                except Exception:
                    pass
            self.run_on_ui_thread(self._set_buttons_running, False)

if __name__ == "__main__":
    root = tk.Tk()
    sv_ttk.set_theme("light")
    app = LibraryApp(root)
    root.mainloop()
