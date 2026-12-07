import requests
from bs4 import BeautifulSoup
import urllib.parse

def test_incheonlib():
    # Test 청라호수도서관 (Cheongna Lake Library)
    # Usually search URL looks like: https://www.incheonlib.go.kr/cnl/search/searchList.do
    # Let's try searching for a common book "해리포터" (Harry Potter)
    keyword = "해리포터"
    url = f"https://www.incheonlib.go.kr/cnl/search/searchList.do?searchKeyword={urllib.parse.quote(keyword)}"
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
    }
    print(f"Testing {url}")
    response = requests.get(url, headers=headers)
    print(f"Status: {response.status_code}")
    if response.status_code == 200:
        soup = BeautifulSoup(response.text, 'html.parser')
        # Print a snippet to see what we got
        print(soup.title.text if soup.title else "No title")
        # Try to find book lists
        items = soup.find_all('div', class_='result_list')
        print(f"Found {len(items)} result_list items")

if __name__ == "__main__":
    test_incheonlib()
