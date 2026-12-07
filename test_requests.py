import requests
import urllib.parse
from bs4 import BeautifulSoup

def test_requests():
    keyword = "눈 내리는 저녁 숲가에 멈춰 서서"
    
    print("1. Incheon Lib (cnl)")
    url = f"https://www.incheonlib.go.kr/cnl/sch/bsch/list.do?searchKeyword={urllib.parse.quote(keyword)}&mnidx=414"
    res = requests.get(url, verify=False)
    if "청구기호" in res.text:
        print("Success for incheonlib!")
        parts = BeautifulSoup(res.text, "html.parser").text.split("청구기호")
        if len(parts) > 1:
            print(parts[1].strip().split("\n")[0].replace(":", "").strip())
    else:
        print("Failed for incheonlib (requests might not get the data)")

    print("\n2. Donggu Lib (songlim)")
    url2 = f"https://lib.icdonggu.go.kr/songlim/search/list.do?searchKeyword={urllib.parse.quote(keyword)}"
    res2 = requests.get(url2, verify=False)
    if "청구기호" in res2.text:
        print("Success for donggu lib!")
        parts = BeautifulSoup(res2.text, "html.parser").text.split("청구기호")
        if len(parts) > 1:
            print(parts[1].strip().split("\n")[0].replace(":", "").replace("]", "").strip())
    else:
        print("Failed for donggu lib")

    print("\n3. Seogu Lib")
    url3 = f"https://lib.ice.go.kr/seogu/intro/search/index.do?menu_idx=295&searchKeyword={urllib.parse.quote(keyword)}"
    res3 = requests.get(url3, verify=False)
    if "청구기호" in res3.text:
        print("Success for seogu lib!")
        parts = BeautifulSoup(res3.text, "html.parser").text.split("청구기호")
        if len(parts) > 1:
            print(parts[1].strip().split("\n")[0].replace(":", "").strip())
    else:
        print("Failed for seogu lib")

if __name__ == "__main__":
    import urllib3
    urllib3.disable_warnings()
    test_requests()
