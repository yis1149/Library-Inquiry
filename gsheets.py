import os
import sys
import re
from google.oauth2 import service_account
from googleapiclient.discovery import build

SCOPES = [
    'https://www.googleapis.com/auth/spreadsheets',
    'https://www.googleapis.com/auth/drive.readonly'
]


def get_credentials_path() -> str:
    """exe 실행 환경(frozen) 및 일반 스크립트 실행 환경에서 credentials.json 경로 자동 탐색"""
    candidates = []

    # 1. PyInstaller frozen exe 환경
    if getattr(sys, 'frozen', False):
        # exe 실행 파일이 위치한 폴더 (가장 우선)
        exe_dir = os.path.dirname(sys.executable)
        candidates.append(os.path.join(exe_dir, 'credentials.json'))

        # PyInstaller 번들 임시 폴더 (_MEIPASS)
        meipass = getattr(sys, '_MEIPASS', None)
        if meipass:
            candidates.append(os.path.join(meipass, 'credentials.json'))

    # 2. 현재 소스 파일(__file__) 위치
    try:
        script_dir = os.path.dirname(os.path.abspath(__file__))
        candidates.append(os.path.join(script_dir, 'credentials.json'))
    except Exception:
        pass

    # 3. 현재 작업 디렉토리 (cwd)
    candidates.append(os.path.join(os.getcwd(), 'credentials.json'))

    for p in candidates:
        if os.path.isfile(p):
            return p

    # 찾지 못한 경우 1순위 후보 반환
    return candidates[0] if candidates else 'credentials.json'


def get_service_account_email() -> str:
    """credentials.json에서 서비스 계정(클라이언트) 이메일 주소 반환"""
    cred_path = get_credentials_path()
    if os.path.isfile(cred_path):
        try:
            import json
            with open(cred_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
                return data.get('client_email', '')
        except Exception:
            pass
    return 'google-api-account@library-inquiry-project.iam.gserviceaccount.com'


_cached_sheets_service = None
_cached_drive_service = None


def get_service():
    """Google Sheets API 서비스 객체 반환 (싱글톤 캐싱)"""
    global _cached_sheets_service
    if _cached_sheets_service is not None:
        return _cached_sheets_service

    cred_path = get_credentials_path()
    if not os.path.isfile(cred_path):
        raise FileNotFoundError(
            f"credentials.json 파일을 찾을 수 없습니다.\n"
            f"확인된 경로: {cred_path}\n"
            f"실행 파일(.exe)과 동일한 폴더에 credentials.json 파일을 넣어주세요."
        )
    creds = service_account.Credentials.from_service_account_file(
        cred_path, scopes=SCOPES
    )
    _cached_sheets_service = build('sheets', 'v4', credentials=creds)
    return _cached_sheets_service


def get_drive_service():
    """Google Drive API 서비스 객체 반환 (싱글톤 캐싱)"""
    global _cached_drive_service
    if _cached_drive_service is not None:
        return _cached_drive_service

    cred_path = get_credentials_path()
    if not os.path.isfile(cred_path):
        raise FileNotFoundError(
            f"credentials.json 파일을 찾을 수 없습니다.\n"
            f"확인된 경로: {cred_path}\n"
            f"실행 파일(.exe)과 동일한 폴더에 credentials.json 파일을 넣어주세요."
        )
    creds = service_account.Credentials.from_service_account_file(
        cred_path, scopes=SCOPES
    )
    _cached_drive_service = build('drive', 'v3', credentials=creds)
    return _cached_drive_service


def list_drive_spreadsheets() -> list[dict]:
    """
    서비스 계정에 공유되거나 소유한 구글 스프레드시트 목록 반환.
    반환 형식: [{'id': str, 'name': str}, ...]
    """
    drive = get_drive_service()
    query = "mimeType='application/vnd.google-apps.spreadsheet' and trashed=false"
    results = drive.files().list(
        q=query,
        spaces='drive',
        fields='files(id, name, modifiedTime)',
        orderBy='modifiedTime desc',
        pageSize=50
    ).execute()
    return results.get('files', [])


def extract_spreadsheet_id(url_or_id: str) -> str:
    """URL 또는 ID 문자열에서 스프레드시트 ID 추출"""
    url_or_id = url_or_id.strip()
    # 1. 일반적인 스프레드시트 URL (/spreadsheets/d/ID)
    match = re.search(r'/spreadsheets/d/([a-zA-Z0-9_-]+)', url_or_id)
    if match:
        return match.group(1)
    # 2. 구글 드라이브 파일 URL (/file/d/ID)
    match_file = re.search(r'/file/d/([a-zA-Z0-9_-]+)', url_or_id)
    if match_file:
        return match_file.group(1)
    # 3. 쿼리 파라미터 (id=ID)
    match_param = re.search(r'[?&]id=([a-zA-Z0-9_-]+)', url_or_id)
    if match_param:
        return match_param.group(1)
    # 4. ID 직접 입력인 경우 그대로 반환
    return url_or_id


def get_sheet_names(spreadsheet_id: str) -> list[str]:
    """스프레드시트의 시트(탭) 이름 목록 반환"""
    service = get_service()
    spreadsheet = service.spreadsheets().get(spreadsheetId=spreadsheet_id).execute()
    sheets = spreadsheet.get('sheets', [])
    return [s['properties']['title'] for s in sheets]


def get_headers(spreadsheet_id: str, sheet_name: str) -> list[str]:
    """지정 시트의 1행(헤더) 반환"""
    service = get_service()
    range_name = f"'{sheet_name}'!1:1"
    result = service.spreadsheets().values().get(
        spreadsheetId=spreadsheet_id,
        range=range_name
    ).execute()
    values = result.get('values', [[]])
    if not values:
        return []
    return values[0]


def get_all_rows(spreadsheet_id: str, sheet_name: str) -> list[list]:
    """지정 시트의 모든 행 반환 (1행 포함)"""
    service = get_service()
    range_name = f"'{sheet_name}'"
    result = service.spreadsheets().values().get(
        spreadsheetId=spreadsheet_id,
        range=range_name,
        valueRenderOption='UNFORMATTED_VALUE'
    ).execute()
    return result.get('values', [])


def col_index_to_letter(col_index: int) -> str:
    """1-based 열 인덱스 → 알파벳 열 문자 변환 (1→A, 27→AA)"""
    letter = ''
    while col_index > 0:
        col_index, remainder = divmod(col_index - 1, 26)
        letter = chr(65 + remainder) + letter
    return letter


def write_cell(spreadsheet_id: str, sheet_name: str, row: int, col: int, value: str):
    """단일 셀에 값 쓰기 (row, col은 1-based)"""
    service = get_service()
    col_letter = col_index_to_letter(col)
    range_name = f"'{sheet_name}'!{col_letter}{row}"
    body = {'values': [[value]]}
    service.spreadsheets().values().update(
        spreadsheetId=spreadsheet_id,
        range=range_name,
        valueInputOption='RAW',
        body=body
    ).execute()


def write_cells_batch(spreadsheet_id: str, sheet_name: str, updates: list[tuple[int, int, str]]):
    """
    여러 셀을 한 번의 API 호출로 일괄 쓰기 (Batch Update).
    updates: [(row, col, value), ...] (row, col은 1-based)
    """
    if not updates:
        return
    service = get_service()
    data = []
    for row, col, value in updates:
        col_letter = col_index_to_letter(col)
        range_name = f"'{sheet_name}'!{col_letter}{row}"
        data.append({
            'range': range_name,
            'values': [[value]]
        })
    body = {
        'valueInputOption': 'RAW',
        'data': data
    }
    service.spreadsheets().values().batchUpdate(
        spreadsheetId=spreadsheet_id,
        body=body
    ).execute()


def write_header_cell(spreadsheet_id: str, sheet_name: str, col: int, header_name: str):
    """헤더 행(1행)의 특정 열에 헤더명 쓰기"""
    write_cell(spreadsheet_id, sheet_name, 1, col, header_name)


def ensure_header_column(spreadsheet_id: str, sheet_name: str, headers: list[str], header_name: str) -> int:
    """
    헤더 목록에서 header_name을 찾아 열 인덱스(1-based) 반환.
    없으면 새 열로 추가 후 인덱스 반환.
    """
    if header_name in headers:
        return headers.index(header_name) + 1
    # 새 열 추가
    new_col = len(headers) + 1
    write_header_cell(spreadsheet_id, sheet_name, new_col, header_name)
    headers.append(header_name)
    return new_col
