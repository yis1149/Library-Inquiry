import urllib.request
import re

html1 = urllib.request.urlopen('https://lib.icdonggu.go.kr/erum/').read().decode('utf-8')
print('erum:', re.findall(r'MANAGE_CODE.*?value="(.*?)"', html1))

html2 = urllib.request.urlopen('https://lib.icdonggu.go.kr/dream/').read().decode('utf-8')
print('dream:', re.findall(r'MANAGE_CODE.*?value="(.*?)"', html2))
