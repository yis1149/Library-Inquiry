from selenium import webdriver
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
import urllib.parse
import time

def test():
    options = Options()
    options.add_argument('--headless')
    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)
    
    keyword = "널 만나서 행복해"
    lib_prefix = "cni"
    mnidx = "456" if lib_prefix == "cni" else "414"
    url = f"https://www.incheonlib.go.kr/{lib_prefix}/sch/bsch/list.do?searchKeyword={urllib.parse.quote(keyword)}&mnidx={mnidx}"
    driver.get(url)
    
    time.sleep(3)
    
    clean_keyword = keyword.replace(" ", "")
    lib_name_check = "청라국제" if lib_prefix == "cni" else "청라호수"
    
    items = driver.find_elements(By.CSS_SELECTOR, "ul.prgcontent")
    for item in items:
        try:
            title_elem = item.find_element(By.CSS_SELECTOR, ".title")
            title = title_elem.text.replace(" ", "")
            
            pginfo_lis = item.find_elements(By.CSS_SELECTOR, "ul.pginfo li")
            lib_name = ""
            call_no = ""
            for li in pginfo_lis:
                text = li.text
                if text.startswith("자료실"):
                    lib_name = text.replace("자료실", "").strip()
                elif text.startswith("청구기호"):
                    call_no = text.replace("청구기호", "").strip()
                    
            print(f"Title: {title}")
            print(f"Lib: {lib_name}")
            print(f"Call No: {call_no}")
            
            if clean_keyword in title and lib_name_check in lib_name:
                print("MATCH FOUND:", call_no.replace(":", "").replace("]", "").strip())
        except Exception as e:
            print("Error parsing item:", e)
            continue

if __name__ == "__main__":
    test()
