import threading
import json
import re
import time
import queue
from flask import Flask, render_template, request, jsonify, Response, stream_with_context

import gsheets
from crawler import LIBRARY_MAP, create_driver

app = Flask(__name__)

# --- 전역 상태 관리 ---
search_state = {
    "running": False,
    "stop_requested": False,
    "progress": {
        "total": 0,
        "current": 0,
        "success": 0,
        "failed": 0,
        "current_title": "대기 중",
        "current_lib": "",
        "lib_states": {name: "idle" for name in LIBRARY_MAP.keys()},
        "percent": 0,
        "logs": [],
        "done": False,
        "error": None
    }
}
progress_queue = queue.Queue()


def reset_progress(total=0):
    search_state["progress"] = {
        "total": total,
        "current": 0,
        "success": 0,
        "failed": 0,
        "current_title": "대기 중",
        "current_lib": "",
        "lib_states": {name: "idle" for name in LIBRARY_MAP.keys()},
        "percent": 0,
        "logs": [],
        "done": False,
        "error": None
    }


def push_event(event_type: str, data: dict):
    """SSE 이벤트 큐에 데이터 추가"""
    progress_queue.put({"type": event_type, "data": data})


def log(message: str):
    search_state["progress"]["logs"].append(message)
    push_event("log", {"message": message})


# ─────────────────────────────────────────
# API 엔드포인트
# ─────────────────────────────────────────

@app.route('/')
def index():
    return render_template('index.html', libraries=list(LIBRARY_MAP.keys()))


@app.route('/api/connect', methods=['POST'])
def api_connect():
    """스프레드시트 URL/ID 연결 → 시트 목록 반환"""
    data = request.get_json()
    url_or_id = data.get('url', '').strip()
    if not url_or_id:
        return jsonify({"error": "URL 또는 ID를 입력해주세요."}), 400
    try:
        sheet_id = gsheets.extract_spreadsheet_id(url_or_id)
        sheets = gsheets.get_sheet_names(sheet_id)
        return jsonify({"sheet_id": sheet_id, "sheets": sheets})
    except Exception as e:
        return jsonify({"error": f"연결 실패: {str(e)}"}), 500


@app.route('/api/headers', methods=['POST'])
def api_headers():
    """시트 선택 → 헤더(열 목록) 반환"""
    data = request.get_json()
    sheet_id = data.get('sheet_id', '')
    sheet_name = data.get('sheet_name', '')
    if not sheet_id or not sheet_name:
        return jsonify({"error": "sheet_id 또는 sheet_name 누락"}), 400
    try:
        headers = gsheets.get_headers(sheet_id, sheet_name)
        # 열 문자 + 헤더명 형태로 반환 (예: "A열: 도서명")
        col_options = []
        for i, h in enumerate(headers):
            col_letter = gsheets.col_index_to_letter(i + 1)
            col_options.append({
                "value": i + 1,
                "label": f"{col_letter}열: {h}",
                "header": h
            })
        return jsonify({"headers": col_options})
    except Exception as e:
        return jsonify({"error": f"헤더 불러오기 실패: {str(e)}"}), 500


@app.route('/api/search/start', methods=['POST'])
def api_search_start():
    """검색 시작"""
    if search_state["running"]:
        return jsonify({"error": "이미 검색이 진행 중입니다."}), 400

    data = request.get_json()
    sheet_id = data.get('sheet_id', '')
    sheet_name = data.get('sheet_name', '')
    title_col = int(data.get('title_col', 0))       # 1-based
    author_col = data.get('author_col')              # 1-based or None
    author_col = int(author_col) if author_col else None
    search_mode = data.get('search_mode', '처음부터')
    selected_libs = data.get('selected_libs', [])
    # {lib_name: col_index(1-based) or None}
    lib_col_map = data.get('lib_col_map', {})
    # {lib_name: bool}
    lib_clean_map = data.get('lib_clean_map', {})

    if not sheet_id or not sheet_name or not title_col or not selected_libs:
        return jsonify({"error": "필수 파라미터가 누락되었습니다."}), 400

    search_state["running"] = True
    search_state["stop_requested"] = False
    reset_progress()

    thread = threading.Thread(
        target=run_search_thread,
        args=(sheet_id, sheet_name, title_col, author_col,
              search_mode, selected_libs, lib_col_map, lib_clean_map),
        daemon=True
    )
    thread.start()
    return jsonify({"status": "started"})


@app.route('/api/search/stop', methods=['POST'])
def api_search_stop():
    """검색 중지 요청"""
    if not search_state["running"]:
        return jsonify({"error": "진행 중인 검색이 없습니다."}), 400
    search_state["stop_requested"] = True
    return jsonify({"status": "stop_requested"})


@app.route('/api/progress')
def api_progress():
    """SSE 실시간 진행 스트림"""
    def event_stream():
        # 초기 상태 전송
        yield f"data: {json.dumps({'type': 'state', 'data': search_state['progress']})}\n\n"
        while True:
            try:
                event = progress_queue.get(timeout=30)
                yield f"data: {json.dumps(event)}\n\n"
                if event.get("type") == "done":
                    break
            except queue.Empty:
                # heartbeat
                yield f"data: {json.dumps({'type': 'ping'})}\n\n"

    return Response(
        stream_with_context(event_stream()),
        mimetype='text/event-stream',
        headers={
            'Cache-Control': 'no-cache',
            'X-Accel-Buffering': 'no'
        }
    )


@app.route('/api/status')
def api_status():
    """현재 상태 snapshot 반환"""
    return jsonify(search_state["progress"])


# ─────────────────────────────────────────
# 검색 실행 스레드
# ─────────────────────────────────────────

def run_search_thread(sheet_id, sheet_name, title_col, author_col,
                      search_mode, selected_libs, lib_col_map, lib_clean_map):
    driver = None
    try:
        log("크롬 브라우저를 백그라운드에서 시작합니다...")
        driver = create_driver()
        log("브라우저 시작 완료.")

        # 전체 데이터 읽기
        log(f"'{sheet_name}' 시트 데이터를 불러오는 중...")
        all_rows = gsheets.get_all_rows(sheet_id, sheet_name)
        if not all_rows:
            log("데이터가 없습니다.")
            _finalize(driver, False)
            return

        headers = list(all_rows[0]) if all_rows else []
        # 헤더 패딩 (열 수 부족 시)
        while len(headers) < title_col:
            headers.append("")

        # 도서관별 결과 열 인덱스 확정
        resolved_lib_cols = {}
        for lib_name in selected_libs:
            col_val = lib_col_map.get(lib_name)
            if col_val:
                resolved_lib_cols[lib_name] = int(col_val)
            else:
                header_name = f"{lib_name}_청구기호"
                col_idx = gsheets.ensure_header_column(sheet_id, sheet_name, headers, header_name)
                resolved_lib_cols[lib_name] = col_idx

        # 검색 태스크 구성
        search_tasks = []
        for lib_name in selected_libs:
            col_idx = resolved_lib_cols[lib_name]
            search_func = LIBRARY_MAP[lib_name]
            use_clean = lib_clean_map.get(lib_name, False)

            for row_idx, row in enumerate(all_rows[1:], start=2):
                # 제목 추출
                title_val = row[title_col - 1] if len(row) >= title_col else ""
                title = str(title_val).strip() if title_val else ""
                if not title or title.lower() == "none":
                    continue

                # 작가 추출
                author = ""
                if author_col:
                    author_val = row[author_col - 1] if len(row) >= author_col else ""
                    author = str(author_val).strip() if author_val else ""
                    if author.lower() == "none":
                        author = ""

                # 기존 값 확인 (이어서/오류재검색 모드)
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

        total = len(search_tasks)
        search_state["progress"]["total"] = total
        push_event("state", search_state["progress"])
        log(f"총 {total}건 검색 시작 (모드: {search_mode})")

        if total == 0:
            log("검색 조건에 해당하는 도서가 없습니다.")
            _finalize(driver, False)
            return

        success_cnt = 0
        failed_cnt = 0
        current_lib = None
        stop_aborted = False

        for idx, task in enumerate(search_tasks):
            if search_state["stop_requested"]:
                stop_aborted = True
                log("중지 요청을 받았습니다. 현재까지 진행된 결과를 저장합니다.")
                break

            lib_name, row_idx, search_title, search_author, col_idx, search_func = task

            # 도서관 상태 업데이트
            if lib_name != current_lib:
                if current_lib is not None:
                    search_state["progress"]["lib_states"][current_lib] = "completed"
                    push_event("lib_state", {"lib": current_lib, "state": "completed"})
                current_lib = lib_name
                search_state["progress"]["lib_states"][lib_name] = "searching"
                push_event("lib_state", {"lib": lib_name, "state": "searching"})

            # 진행 상태 업데이트
            display_title = search_title[:35] + "..." if len(search_title) > 35 else search_title
            search_state["progress"]["current"] = idx + 1
            search_state["progress"]["current_title"] = display_title
            search_state["progress"]["current_lib"] = lib_name
            search_state["progress"]["percent"] = int((idx + 1) / total * 100)
            push_event("progress", {
                "current": idx + 1,
                "total": total,
                "percent": search_state["progress"]["percent"],
                "current_title": display_title,
                "current_lib": lib_name
            })

            # 검색 실행
            clean_lib = lib_name.replace("도서관", "").strip()
            author_disp = f" ({search_author})" if search_author else ""
            log(f"[{clean_lib}] [{row_idx}행] {search_title[:20]}{author_disp}...")
            try:
                result = search_func(driver, search_title, search_author)
            except Exception as e:
                try:
                    driver.switch_to.alert.accept()
                except Exception:
                    pass
                log(f"  ⚠ 검색 오류: {e}")
                result = "X"

            # 구글 시트에 결과 즉시 기록
            try:
                gsheets.write_cell(sheet_id, sheet_name, row_idx, col_idx, result)
            except Exception as e:
                log(f"  ⚠ 셀 쓰기 오류: {e}")

            log(f"  → {result}")

            if result != "X" and result != "저자불일치":
                success_cnt += 1
                search_state["progress"]["success"] = success_cnt
            else:
                failed_cnt += 1
                search_state["progress"]["failed"] = failed_cnt

            push_event("stats", {
                "success": success_cnt,
                "failed": failed_cnt
            })

            # 도서관 서버 과부하 및 통신 오류 방지 딜레이
            time.sleep(0.3)

        # 마지막 도서관 완료 처리
        if current_lib and not stop_aborted:
            search_state["progress"]["lib_states"][current_lib] = "completed"
            push_event("lib_state", {"lib": current_lib, "state": "completed"})

        if stop_aborted:
            log("검색이 중지되었습니다. 중지 전까지의 결과가 구글 시트에 저장되었습니다.")
        else:
            log(f"✅ 모든 검색 완료! 성공: {success_cnt}건 / 실패: {failed_cnt}건")
            log("결과가 구글 시트에 실시간으로 기록되었습니다.")

        _finalize(driver, stop_aborted)

    except Exception as e:
        log(f"오류 발생: {str(e)}")
        search_state["progress"]["error"] = str(e)
        push_event("error", {"message": str(e)})
        _finalize(driver, False)


def _finalize(driver, was_stopped: bool):
    if driver:
        try:
            driver.quit()
        except Exception:
            pass
    search_state["running"] = False
    search_state["progress"]["done"] = True
    push_event("done", {
        "was_stopped": was_stopped,
        "success": search_state["progress"]["success"],
        "failed": search_state["progress"]["failed"]
    })


if __name__ == '__main__':
    import socket
    hostname = socket.gethostname()
    local_ip = socket.gethostbyname(hostname)
    print(f"\n{'='*50}")
    print(f"  Library Inquiry Web Server")
    print(f"{'='*50}")
    print(f"  Local:  http://localhost:5000")
    print(f"  Mobile: http://{local_ip}:5000")
    print(f"{'='*50}\n")
    app.run(host='0.0.0.0', port=5000, debug=False, threaded=True)
