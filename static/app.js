/* ═══════════════════════════════════════════
   Library Inquiry Web - app.js
   SSE 실시간 업데이트 + UI 제어
═══════════════════════════════════════════ */

// ── 전역 상태 ──
let sheetId = '';
let sheetName = '';
let eventSource = null;

// ── 유틸리티 ──
function showToast(msg, type = '') {
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.className = `toast ${type} show`;
  setTimeout(() => { t.className = 'toast'; }, 3000);
}

function enableCard(id) {
  document.getElementById(id).classList.remove('disabled');
}

function appendLog(msg) {
  const box = document.getElementById('log-box');
  box.textContent += msg + '\n';
  box.scrollTop = box.scrollHeight;
}

function clearLog() {
  document.getElementById('log-box').textContent = '';
}

// ── 테마 전환 ──
function toggleTheme() {
  const body = document.body;
  const btn = document.getElementById('btn-theme');
  if (body.classList.contains('dark')) {
    body.classList.replace('dark', 'light');
    btn.textContent = '🌙';
  } else {
    body.classList.replace('light', 'dark');
    btn.textContent = '☀️';
  }
}

// ── Step 1: 구글 시트 연결 ──
async function connectSheet() {
  const url = document.getElementById('input-sheet-url').value.trim();
  if (!url) { showToast('URL 또는 ID를 입력해주세요.', 'error'); return; }

  const btn = document.getElementById('btn-connect');
  btn.disabled = true;
  btn.textContent = '연결 중...';

  try {
    const res = await fetch('/api/connect', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ url })
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || '연결 실패');

    sheetId = data.sheet_id;
    // 시트 목록 채우기
    const sel = document.getElementById('select-sheet');
    sel.innerHTML = '<option value="">-- 시트 선택 --</option>';
    data.sheets.forEach(s => {
      const opt = document.createElement('option');
      opt.value = s; opt.textContent = s;
      sel.appendChild(opt);
    });
    sel.disabled = false;

    enableCard('card-sheet-config');
    showToast(`✅ 연결 완료 (${data.sheets.length}개 시트)`, 'success');
  } catch (e) {
    showToast(`❌ ${e.message}`, 'error');
  } finally {
    btn.disabled = false;
    btn.textContent = '연결';
  }
}

// ── Step 2: 시트 선택 → 헤더 로드 ──
async function loadHeaders() {
  sheetName = document.getElementById('select-sheet').value;
  if (!sheetName) return;

  const titleSel = document.getElementById('select-title-col');
  const authorSel = document.getElementById('select-author-col');
  titleSel.innerHTML = '<option value="">불러오는 중...</option>';
  authorSel.innerHTML = '<option value="">-- 선택 안함 --</option>';
  titleSel.disabled = true;
  authorSel.disabled = true;

  try {
    const res = await fetch('/api/headers', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ sheet_id: sheetId, sheet_name: sheetName })
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error);

    titleSel.innerHTML = '<option value="">-- 열 선택 --</option>';
    data.headers.forEach(h => {
      const opt1 = document.createElement('option');
      opt1.value = h.value; opt1.textContent = h.label;
      titleSel.appendChild(opt1);

      const opt2 = opt1.cloneNode(true);
      authorSel.appendChild(opt2);
    });

    // 결과 열 콤보박스도 업데이트
    document.querySelectorAll('.lib-result-col').forEach(sel => {
      sel.innerHTML = '<option value="">빈 열 자동 추가</option>';
      data.headers.forEach(h => {
        const opt = document.createElement('option');
        opt.value = h.value; opt.textContent = h.label;
        sel.appendChild(opt);
      });
    });

    titleSel.disabled = false;
    authorSel.disabled = false;
    enableCard('card-lib-config');
    enableCard('card-run');
    document.getElementById('btn-start').disabled = false;
    showToast(`열 ${data.headers.length}개 로드 완료`, 'success');
  } catch (e) {
    showToast(`❌ ${e.message}`, 'error');
    titleSel.innerHTML = '<option value="">오류 발생</option>';
  }
}

// ── Step 3: 도서관 체크박스 토글 ──
function onLibToggle(checkbox) {
  const lib = checkbox.dataset.lib;
  const row = checkbox.closest('.lib-row');
  const resultSel = row.querySelector('.lib-result-col');
  const cleanChk = row.querySelector('.lib-clean-check');

  if (checkbox.checked) {
    resultSel.disabled = false;
    cleanChk.disabled = false;
    row.style.background = 'var(--badge-bg)';
  } else {
    resultSel.disabled = true;
    cleanChk.disabled = true;
    row.style.background = '';
  }
}

// ── Step 4: 검색 시작 ──
async function startSearch() {
  const titleCol = document.getElementById('select-title-col').value;
  if (!titleCol) { showToast('책 제목 열을 선택해주세요.', 'error'); return; }

  const selectedLibs = [];
  const libColMap = {};
  const libCleanMap = {};

  document.querySelectorAll('.lib-checkbox:checked').forEach(chk => {
    const lib = chk.dataset.lib;
    selectedLibs.push(lib);
    const row = chk.closest('.lib-row');
    const colVal = row.querySelector('.lib-result-col').value;
    if (colVal) libColMap[lib] = parseInt(colVal);
    libCleanMap[lib] = row.querySelector('.lib-clean-check').checked;
  });

  if (!selectedLibs.length) { showToast('도서관을 하나 이상 선택해주세요.', 'error'); return; }

  const authorCol = document.getElementById('select-author-col').value || null;

  // 버튼 상태
  document.getElementById('btn-start').disabled = true;
  document.getElementById('btn-stop').disabled = false;
  clearLog();
  resetStats();

  // SSE 연결
  connectSSE();

  try {
    const res = await fetch('/api/search/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        sheet_id: sheetId,
        sheet_name: sheetName,
        title_col: parseInt(titleCol),
        author_col: authorCol ? parseInt(authorCol) : null,
        search_mode: document.getElementById('select-mode').value,
        selected_libs: selectedLibs,
        lib_col_map: libColMap,
        lib_clean_map: libCleanMap
      })
    });
    const data = await res.json();
    if (!res.ok) {
      showToast(`❌ ${data.error}`, 'error');
      resetButtons();
    }
  } catch (e) {
    showToast(`❌ 시작 오류: ${e.message}`, 'error');
    resetButtons();
  }
}

// ── Step 4: 검색 중지 ──
async function stopSearch() {
  document.getElementById('btn-stop').disabled = true;
  try {
    await fetch('/api/search/stop', { method: 'POST' });
    showToast('중지 요청을 보냈습니다.', '');
  } catch (e) {
    showToast('중지 요청 실패', 'error');
  }
}

// ── SSE 실시간 수신 ──
function connectSSE() {
  if (eventSource) { eventSource.close(); }
  eventSource = new EventSource('/api/progress');

  eventSource.onmessage = (e) => {
    const event = JSON.parse(e.data);
    handleEvent(event);
  };

  eventSource.onerror = () => {
    // 연결 오류는 무시 (검색 완료 시 서버가 스트림 종료)
  };
}

function handleEvent(event) {
  const { type, data } = event;

  if (type === 'ping') return;

  if (type === 'state') {
    // 초기 상태 전체 반영
    updateStats(data.total, data.current, data.success, data.failed, data.current_title, data.percent);
    Object.entries(data.lib_states || {}).forEach(([lib, state]) => updateLibStatus(lib, state));
    return;
  }

  if (type === 'progress') {
    document.getElementById('stat-current').textContent = `${data.current} / ${data.total}`;
    document.getElementById('stat-curr-title').textContent = data.current_title;
    document.getElementById('progress-fill').style.width = `${data.percent}%`;
    document.getElementById('progress-pct').textContent = `${data.percent}% (${data.current}/${data.total})`;
    document.getElementById('stat-total').textContent = data.total;
    return;
  }

  if (type === 'stats') {
    document.getElementById('stat-success').textContent = data.success;
    document.getElementById('stat-failed').textContent = data.failed;
    return;
  }

  if (type === 'lib_state') {
    updateLibStatus(data.lib, data.state);
    return;
  }

  if (type === 'log') {
    appendLog(data.message);
    return;
  }

  if (type === 'done') {
    eventSource.close();
    resetButtons();
    const msg = data.was_stopped
      ? `⏹ 중지됨 — 성공: ${data.success}건 / 실패: ${data.failed}건`
      : `✅ 완료 — 성공: ${data.success}건 / 실패: ${data.failed}건`;
    showToast(msg, data.was_stopped ? '' : 'success');
    return;
  }

  if (type === 'error') {
    eventSource.close();
    resetButtons();
    showToast(`❌ 오류: ${data.message}`, 'error');
    return;
  }
}

// ── UI 업데이트 헬퍼 ──
function updateStats(total, current, success, failed, title, percent) {
  document.getElementById('stat-total').textContent = total || '-';
  document.getElementById('stat-current').textContent = current ? `${current} / ${total}` : '-';
  document.getElementById('stat-success').textContent = success || 0;
  document.getElementById('stat-failed').textContent = failed || 0;
  document.getElementById('stat-curr-title').textContent = title || '대기 중';
  document.getElementById('progress-fill').style.width = `${percent || 0}%`;
  document.getElementById('progress-pct').textContent = `${percent || 0}% (${current || 0}/${total || 0})`;
}

function resetStats() {
  updateStats(0, 0, 0, 0, '대기 중', 0);
  // 도서관 상태 초기화
  document.querySelectorAll('.lib-status').forEach(el => {
    el.querySelector('.dot').className = 'dot dot-idle';
    el.querySelector('.status-text').textContent = '대기중';
  });
}

function updateLibStatus(libName, state) {
  // lib-row 중 data-lib 매칭
  const checkbox = document.querySelector(`.lib-checkbox[data-lib="${libName}"]`);
  if (!checkbox) return;
  const row = checkbox.closest('.lib-row');
  const statusEl = row.querySelector('.lib-status');
  if (!statusEl) return;

  const dot = statusEl.querySelector('.dot');
  const txt = statusEl.querySelector('.status-text');

  dot.className = 'dot';
  if (state === 'idle') { dot.classList.add('dot-idle'); txt.textContent = '대기중'; }
  else if (state === 'searching') { dot.classList.add('dot-searching'); txt.textContent = '검색중'; }
  else if (state === 'completed') { dot.classList.add('dot-completed'); txt.textContent = '완료'; }
}

function resetButtons() {
  document.getElementById('btn-start').disabled = false;
  document.getElementById('btn-stop').disabled = true;
}

// ── 초기화 ──
document.addEventListener('DOMContentLoaded', () => {
  // Enter 키로 연결
  document.getElementById('input-sheet-url').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') connectSheet();
  });
});
