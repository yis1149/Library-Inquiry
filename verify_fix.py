"""수정 후 headless 모드 검증 스크립트"""
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager
import urllib.parse, re

def clean_author_name(name):
    if not name: return ''
    name = re.sub(r"[().'?!:,&]", '', name).replace(' ', '').lower()
    for s in ['지음','저자','글그림','쓰고그림','그림','편저','역','옮김','글','저']:
        if name.endswith(s):
            name = name[:-len(s)]; break
    return name

options = Options()
options.add_argument('--headless')
options.add_argument('--no-sandbox')
options.add_argument('--disable-dev-shm-usage')
driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)

title = '널 만나서 행복해'
author = '여주비'
keyword = title.strip()  # 수정: 제목만으로 검색
url = f'https://lib.jemulpo.go.kr/libsearch/book/bookSearchList.do?MANAGE_CODE=MA&keyword={urllib.parse.quote(keyword)}'
print(f'[URL] {url}')
driver.get(url)

try:
    WebDriverWait(driver, 10).until(
        lambda d: '검색결과가 없습니다' in d.find_element(By.TAG_NAME, 'body').text
                  or '청구기호' in d.find_element(By.TAG_NAME, 'body').text
    )
except Exception as e:
    print(f'[타임아웃] {e}')

body = driver.find_element(By.TAG_NAME, 'body').text
print(f'[청구기호 포함]: {"청구기호" in body}')
print(f'[검색결과없음]: {"검색결과가 없습니다" in body}')

if '청구기호' in body:
    parts = body.split('청구기호')
    ct = re.sub(r"[().'?!:,&]", '', title).replace(' ', '').lower()
    ca = clean_author_name(author)
    print(f'[정제제목]: {ct!r}')
    print(f'[정제저자]: {ca!r}')
    print(f'[분할개수]: {len(parts)-1}개')
    for i in range(len(parts) - 1):
        ptc = re.sub(r"[().'?!:,&]", '', parts[i]).replace(' ', '').lower()
        callno = parts[i+1].strip().split('\n')[0].replace(':', '').replace(']', '').strip()
        match_title = ct in ptc
        match_author = ca in ptc if ca else True
        print(f'  [{i+1}] 제목매칭={match_title} | 저자매칭={match_author} | 청구기호={callno!r}')

driver.quit()
print('완료')
