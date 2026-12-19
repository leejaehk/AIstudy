// AI 스터디메이트 - 화면 전환, 학습 기록, 학습 계획

const $ = (sel) => document.querySelector(sel);

/* 태그를 만들고 class 를 붙인다. make('div', 'quiz-body') */
function make(tag, className) {
  const el = document.createElement(tag);
  if (className) el.className = className;
  return el;
}

/* 화면에 없는 자리에 손을 대도 멈추지 않게. 예전 화면(HTML)이 브라우저에
   남아 있을 때 스크립트 전체가 죽는 것을 막는다. */
function on(sel, event, handler) {
  const el = $(sel);
  if (el) el.addEventListener(event, handler);
  return el;
}

/* 앱 전체가 함께 보는 값 — 아래 코드보다 먼저 선언해야 한다 */
let me = { user: null, has_users: false };   // 지금 로그인한 사람
let quitting = false;                        // 앱 종료를 눌렀는지
let billing = { plans: [], orders: [] };     // 결제 화면이 보는 값
let pickedPlan = null;                       // 결제 화면에서 고른 기간
let memberDays = 30;                         // 관리자가 회원을 켤 때 기본 기간

/* ── 서버와 주고받기 ───────────────────────────────────── */

async function api(path, method = 'GET', body) {
  const res = await fetch(path, {
    method,
    headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  // 쓰던 도중 로그인이 풀렸으면 로그인 화면으로 돌려보낸다.
  // 로그인·재설정 화면에서 틀린 경우(me.user 가 없음)는 메시지만 보여준다.
  if (res.status === 401 && me.user) {
    signedOut(true);
    go('login');
    // 왜 풀렸는지(예: 임시 비밀번호 시간이 지남) 로그인 화면에 보여 준다
    if (data.error && data.error !== '로그인이 필요합니다') authError($('#li-msg'), data.error);
  }
  if (res.status === 403 && data.must_change && me.user) {
    me.pw_temp = true;
    if (location.hash !== '#account') go('account');
  }
  if (!res.ok) {
    const err = new Error(data.error || '문제가 생겼어요');
    err.data = data;             // need_pin 처럼 서버가 덧붙인 것을 볼 수 있게
    throw err;
  }
  return data;
}

/* ── 살아있음 알리기 ───────────────────────────────────────
   창이 열려 있는 동안 서버에 신호를 보낸다. AUTO_STOP_SECONDS 를 켜 두면
   신호가 끊겼을 때 서버(검은 창)가 스스로 종료된다.               */

const ping = () => (quitting ? null : fetch('/api/ping').catch(() => {}));
ping();
const pingTimer = setInterval(ping, 5000);
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) ping();   // 다시 앞으로 왔을 때 바로 알린다
});

/* ── 화면 전환 ─────────────────────────────────────────────
   화면을 주소(#home, #plan ...)에 실어 둔다. 이렇게 해야 폰의
   뒤로가기 버튼이 앱을 닫지 않고 이전 화면으로 돌아간다.        */

function render() {
  // "" | signup | login | find-id | reset | home | 카드key | 카드key/하위(과목)
  const route = location.hash.slice(1);
  const [head, sub] = route.split('/');
  const card = head && document.querySelector(`.menu-card[data-key="${head}"]`);

  if (quitting) return;   // 종료 화면은 그대로 둔다

  // 임시 비밀번호로 들어왔으면 새 비밀번호를 정할 때까지 계정 설정에만 둔다
  if (me.user && me.pw_temp && head !== 'account') {
    location.replace('#account');
    return;
  }

  let id = 'splash';
  if (head === 'signup' || head === 'login' || head === 'find-id'
      || head === 'reset') {
    id = head;
  } else if (head === 'account') {
    if (!me.user) {
      location.replace(`#${me.has_users ? 'login' : 'signup'}`);
      return;
    }
    id = 'account';
    openAccount();
  } else if (head === 'billing') {
    if (!me.user) {
      location.replace(`#${me.has_users ? 'login' : 'signup'}`);
      return;
    }
    id = 'billing';
    loadBilling();
  } else if (head === 'admin') {
    // 관리자만 볼 수 있는 화면. 아니면 조용히 홈으로 돌려보낸다.
    if (!me.user) {
      location.replace(`#${me.has_users ? 'login' : 'signup'}`);
      return;
    }
    if (!me.admin) {
      location.replace('#home');
      return;
    }
    id = 'admin';
    loadAccounts();
  } else if (card || head === 'home') {
    // 로그인해야 볼 수 있는 화면 — 안 했으면 계정 화면으로 보낸다
    if (!me.user) {
      location.replace(`#${me.has_users ? 'login' : 'signup'}`);
      return;
    }
    id = card ? 'detail' : 'home';
    if (card) openDetail(card.dataset, sub);
  }

  document.querySelectorAll('.screen').forEach((s) => {
    s.classList.toggle('active', s.id === id);
  });
  window.scrollTo(0, 0);
  if (id === 'home') {
    $('#who').textContent = me.name || me.user;
    renderSchoolChip();
    renderTierChip();
    renderBillEntry();
    $('#admin-entry').hidden = !me.admin;
    // 서버 끄기·다시 켜기는 서버장(SERVER_OWNERS)만 보인다
    $('#shutdown').hidden = !me.owner;
    $('#shutdown-dot').hidden = !me.owner;
    $('#restart').hidden = !me.owner;
    $('#restart-dot').hidden = !me.owner;
    renderPinWarn();
    loadUsage();
  }
}

/* 서버장·관리자가 아직 처음 관리 PIN(123456)이면 홈 맨 위에 알린다.
   PIN 은 서버 PC에서만 바꿀 수 있으므로, 폰에서는 그렇게 안내한다. */
function renderPinWarn() {
  const show = !!(me.protected && me.pin_default);
  $('#pin-warn').hidden = !show;
  if (!show) return;
  $('#pin-warn-text').textContent = me.on_server_pc
    ? '지금 관리 PIN이 처음 PIN(123456)이에요. 누구나 알 수 있는 번호라, '
      + '바꾸기 전에는 폰에서 이 계정으로 로그인할 수 없습니다.'
    : '지금 관리 PIN이 처음 PIN(123456)이에요. 서버 PC에서 바꿔 주세요.';
  $('#pin-warn-go').hidden = !me.on_server_pc;
}
on('#pin-warn-go', 'click', () => go('account'));

function go(route) {
  const next = route ? `#${route}` : '#';   // 빈 값 = 표지로
  if (location.hash === next || (!route && !location.hash)) render();
  else location.hash = next;
}

window.addEventListener('hashchange', render);

/* 로그아웃·계정 삭제·로그인 풀림 때 부른다. 다음 사람이 앞 사람의 화면
   (찾은 문제, 고른 과목, 시험 과목, 문제집 거르기, 재던 시간 등)을 보지 않게
   비우고, 색도 기본으로 돌린다. 학교 목록(levels)은 가입 화면에 필요해 남긴다. */
function signedOut(hasUsers) {
  me = { user: null, has_users: hasUsers, levels: me.levels };
  applyTheme(DEFAULT_THEME);
  applyDark(DEFAULT_DARK);
  if (재는중) { clearInterval(재는중.박자); 재는중 = null; }
  currentSubject = null;
  pendingStart = null;
  quizData = { items: [], wrong: [], total: 0 };
  queue = [];
  wrongFilter = '';
  stateFilter = '';
  넣은과목 = [];
  모든과목 = [];
  bookOwner = '';
  bookPage = { offset: 0, items: [] };
  ['#find-word', '#find-day', '#book-q', '#exam-title', '#exam-date'].forEach((sel) => {
    const el = $(sel);
    if (el) el.value = '';
  });
  ['#book-level', '#book-subject'].forEach((sel) => { $(sel).value = ''; });
  $('#book-sort').value = 'new';
  $('#book-view').value = 'all';
  $('#find-result').hidden = true;
  $('#find-list').textContent = '';
  $('#similar-list').textContent = '';
  $('#book-list').textContent = '';
  $('#wrong-share-preview').hidden = true;
  showMsg($('#wrong-share-msg'), '');
}

// 누가 로그인해 있는지 먼저 확인한 뒤 화면을 그린다
async function start() {
  try {
    me = await api('/api/me');
  } catch (err) {
    me = { user: null, has_users: false };
  }
  applyTheme(me.theme);
  applyDark(me.dark);
  fillClockPick();      // 시각·시간 고르개는 미리 채워 둔다
  fillDayPick();        // (카드를 열 때만 채우면 비어 보일 수 있다)
  render();
}

if (document.readyState === 'loading') {
  window.addEventListener('DOMContentLoaded', start);
} else {
  start();   // 스크립트가 늦게 실행돼 DOMContentLoaded 를 놓친 경우
}

document.querySelectorAll('[data-go]').forEach((el) => {
  el.addEventListener('click', () => go(el.dataset.go));
});

document.querySelectorAll('.menu-card').forEach((card) => {
  card.addEventListener('click', () => go(card.dataset.key));
});

/* ── 계정 만들기 / 로그인 / 로그아웃 ───────────────────── */

/* 비밀번호 칸마다 '보기' 버튼을 붙인다. 저장된 비밀번호를 꺼내오는 게 아니라
   지금 입력한 글자를 잠깐 보여주는 것뿐이다 (오타 확인용). */
const pwToggles = [];

document.querySelectorAll('input[type="password"]').forEach((input) => {
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'pw-toggle';

  const setShown = (shown) => {
    input.type = shown ? 'text' : 'password';
    btn.textContent = shown ? '숨기기' : '보기';
    btn.setAttribute('aria-label', shown ? '비밀번호 숨기기' : '비밀번호 보기');
  };
  setShown(false);

  btn.addEventListener('click', () => {
    setShown(input.type === 'password');
    input.focus();
  });

  input.classList.add('has-toggle');
  input.parentElement.appendChild(btn);
  pwToggles.push(() => setShown(false));
});

function hideAllPasswords() {
  pwToggles.forEach((reset) => reset());
}

function authError(box, message) {
  box.textContent = message;
  box.hidden = !message;
}

async function submitAuth(path, body, msgBox, button) {
  button.disabled = true;
  authError(msgBox, '');
  try {
    me = await api(path, 'POST', body);
    me.has_users = true;
    applyTheme(me.theme);        // 로그인한 사람이 고른 색으로
    applyDark(me.dark);
    go('home');
  } catch (err) {
    authError(msgBox, err.message);
  } finally {
    button.disabled = false;
  }
}

$('#signup-form').addEventListener('submit', (e) => {
  e.preventDefault();
  submitAuth('/api/signup', {
    username: $('#su-id').value.trim(),
    name: $('#su-name').value.trim(),
    birth: $('#su-birth').value,
    level: $('#su-level').value,
    grade: $('#su-grade').value,
    password: $('#su-pw').value,
    password2: $('#su-pw2').value,
    remember: $('#su-keep').checked,
  }, $('#su-msg'), e.target.querySelector('.btn-auth'));
});

/* 관리자·서버장은 비밀번호가 맞으면 서버가 need_pin 을 보낸다.
   그때 관리 PIN 칸을 띄우고, 다음 로그인에 PIN 을 함께 보낸다. */
function hidePinBox() {
  $('#li-pin-box').hidden = true;
  $('#li-pin').value = '';
}
$('#li-id').addEventListener('input', hidePinBox);   // 다른 아이디면 PIN 칸을 치운다

$('#login-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const button = e.target.querySelector('.btn-auth');
  const msgBox = $('#li-msg');
  const body = {
    username: $('#li-id').value.trim(),
    password: $('#li-pw').value,
    remember: $('#li-keep').checked,
  };
  if (!$('#li-pin-box').hidden) body.pin = $('#li-pin').value.trim();

  button.disabled = true;
  authError(msgBox, '');
  try {
    me = await api('/api/login', 'POST', body);
    me.has_users = true;
    hidePinBox();
    applyTheme(me.theme);
    applyDark(me.dark);
    go('home');
  } catch (err) {
    if (err.data && err.data.need_pin) {
      $('#li-pin-box').hidden = false;
      $('#li-pin').focus();
    }
    authError(msgBox, err.message);
  } finally {
    button.disabled = false;
  }
});

$('#find-id-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const button = e.target.querySelector('.btn-auth');
  const found = $('#fi-found');
  button.disabled = true;
  found.hidden = true;
  authError($('#fi-msg'), '');
  try {
    const data = await api('/api/find-id', 'POST', {
      name: $('#fi-name').value.trim(),
      birth: $('#fi-birth').value,
    });
    found.textContent = `찾은 아이디: ${data.ids.join(', ')}`;
    found.hidden = false;
  } catch (err) {
    authError($('#fi-msg'), err.message);
  } finally {
    button.disabled = false;
  }
});

/* 비밀번호를 잊었을 때: 임시 비밀번호(123456)로 돌린 뒤 로그인 화면으로 보낸다.
   로그인하면 새 비밀번호를 정할 때까지 계정 설정에만 머문다. */
$('#reset-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const button = e.target.querySelector('.btn-auth');
  button.disabled = true;
  authError($('#rs-msg'), '');
  try {
    const data = await api('/api/reset-password', 'POST', {
      username: $('#rs-id').value.trim(),
      birth: $('#rs-birth').value,
    });
    $('#reset-form').reset();
    hidePinBox();
    $('#li-id').value = data.username;
    $('#li-pw').value = '';
    go('login');
    authError($('#li-msg'), `비밀번호를 임시 비밀번호 ${data.temp_password}(으)로 `
      + `바꿨어요. ${data.minutes}분 안에 로그인해서 새 비밀번호를 정해 주세요.`);
    $('#li-pw').focus();
  } catch (err) {
    authError($('#rs-msg'), err.message);
  } finally {
    button.disabled = false;
  }
});

$('#logout').addEventListener('click', async () => {
  try {
    await api('/api/logout', 'POST');
  } catch (err) {
    // 서버에 못 닿아도 화면에서는 로그아웃한 것으로 둔다
  }
  signedOut(true);
  document.querySelectorAll('.auth-card input').forEach((i) => {
    if (i.type !== 'checkbox') i.value = '';
  });
  hideAllPasswords();   // 다시 가려 둔다
  go('login');
});

/* ── 앱 닫기 / 서버 끄기 ───────────────────────────────── */

function showBye(title, text) {
  quitting = true;
  clearInterval(pingTimer);
  $('#bye-title').textContent = title;
  $('#bye-text').textContent = text;
  document.querySelectorAll('.screen').forEach((s) => {
    s.classList.toggle('active', s.id === 'bye');
  });
  window.scrollTo(0, 0);
}

/* 이 화면만 닫는다. 서버는 그대로 켜 둔다. 브라우저가 창 닫기를 막으면
   안내 화면이 남는다. */
$('#quit').addEventListener('click', () => {
  showBye('앱을 닫았습니다', '이 창은 닫으셔도 됩니다.');
  window.close();
});

/* 서버장만 보인다. 서버를 껐다가 새로 켠다. 잠깐 끊겼다가 다시 이어진다. */
$('#restart').addEventListener('click', async () => {
  const msg = '서버를 다시 켤까요?\n\n'
    + '몇 초 동안 모든 사람의 접속이 끊겼다가 다시 이어집니다.\n'
    + '계획과 기록은 그대로 남습니다.';
  if (!window.confirm(msg)) return;

  try {
    const res = await fetch('/api/restart', { method: 'POST' });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      window.alert(data.error || '서버를 다시 켜지 못했습니다');
      return;
    }
  } catch (err) {
    // 서버가 답을 보낸 뒤 꺼지므로, 응답이 끊겨도 정상이다
  }
  showBye('서버를 다시 켜는 중입니다', '잠시만 기다려 주세요…');

  // 새 서버가 켜질 때까지 1초마다 물어보고, 켜지면 화면을 새로 연다
  const started = Date.now();
  const wait = setInterval(async () => {
    try {
      const res = await fetch('/api/ping', { cache: 'no-store' });
      if (res.ok && Date.now() - started > 2500) {
        clearInterval(wait);
        location.reload();
      }
    } catch (err) {
      // 아직 켜지는 중
    }
    if (Date.now() - started > 30000) {
      clearInterval(wait);
      $('#bye-text').textContent = '서버가 다시 켜지지 않았습니다. '
        + '서버 PC에서 웹앱 실행.bat 을 실행해 주세요.';
    }
  }, 1000);
});

/* 서버장만 보인다. 서버가 꺼지면 모든 사람의 접속이 끊긴다. */
$('#shutdown').addEventListener('click', async () => {
  const msg = '서버를 끌까요?\n\n'
    + '모든 사람의 접속이 끊깁니다.\n계획과 기록은 그대로 남습니다.\n'
    + '다시 켜려면 서버 PC에서 웹앱 실행.bat 을 실행해야 합니다.';
  if (!window.confirm(msg)) return;

  try {
    const res = await fetch('/api/shutdown', { method: 'POST' });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      window.alert(data.error || '서버를 끄지 못했습니다');
      return;
    }
  } catch (err) {
    // 서버는 답을 보낸 뒤 스스로 꺼지므로, 응답이 끊겨도 정상이다
  }
  showBye('서버를 껐습니다',
    '이 창은 닫으셔도 됩니다. 다시 쓰려면 웹앱 실행.bat 을 실행하세요.');
});

/* ── 오늘 사용횟수 ─────────────────────────────────────────
   과목마다 오늘 몇 번 풀었는지·남았는지. 복습·AI 질문·학습 계획 체크는
   이 숫자에 들어가지 않는다.                                        */

let usage = { counts: {}, done: 0, goal: 5 };

async function loadUsage() {
  try {
    usage = await api('/api/usage');
    renderUsage();
  } catch (err) {
    // 서버에 닿지 못해도 나머지 화면은 그대로 쓸 수 있게 둔다
  }
}

function renderUsage() {
  // 홈에는 총합을 두지 않는다 (과목마다 따로 세는 편이 덜 헷갈림).
  // 사용 횟수는 각 과목 화면과 AI 질문 화면에서 보여 준다.
  rememberSubjects(usage.subjects);
  // 관리자·서버장: 입금을 확인할 주문이 있으면 홈에 알린다
  const n = usage.pending_orders || 0;
  $('#pay-warn').hidden = !(me.admin && n > 0);
  $('#pay-warn-title').textContent = `💰 입금 확인할 주문 ${n}개`;
}
on('#pay-warn', 'click', () => go('admin'));

/* ── 카드 → 상세 화면 ──────────────────────────────────── */

// 카드마다 어떤 화면(panel)을 보여줄지
const PANELS = ['panel-plan', 'panel-quiz', 'panel-wrong', 'panel-ask'];
const PANEL_OF = { plan: 'panel-plan', quiz: 'panel-quiz',
                   wrong: 'panel-wrong', ask: 'panel-ask' };

function openDetail({ key, title, color }, sub) {
  $('#detail').style.setProperty('--accent', color);
  $('#detail-title').textContent = title;
  $('#dday').hidden = true;
  $('#ask-count').hidden = true;
  $('#quiz-left').hidden = true;

  const panel = PANEL_OF[key];
  PANELS.forEach((id) => { $(`#${id}`).hidden = id !== panel; });

  if (key === 'plan') {
    loadPlans();
  } else if (key === 'quiz') {
    // 새로고침하면 과목 이름을 아직 모를 수 있다. 그래도 그 과목으로 열고,
    // 없는 과목이면 서버가 알려 준다.
    currentSubject = sub || null;
    if (currentSubject && SUBJECT_NAMES[currentSubject]) {
      $('#detail-title').textContent = `${SUBJECT_NAMES[currentSubject]} 문제`;
    }
    loadQuiz();
  } else if (key === 'wrong') {
    loadQuiz();
  } else if (key === 'ask') {
    loadAsks();
  }
}

/* ── AI에게 질문 ─────────────────────────────────────────
   글을 실제로 써서 보낼 때만 횟수가 오른다. 빈 칸이면 오르지 않는다. */

async function loadAsks() {
  try {
    const data = await api('/api/asks');
    usage = data.usage;
    renderAsks(data.items);
  } catch (err) {
    showMsg($('#ask-msg'), '질문을 불러오지 못했어요.');
  }
}

function renderAsks(items) {
  renderAskCount();

  const list = $('#ask-list');
  list.textContent = '';
  items.forEach((item) => {
    const li = make('li', 'quiz-item ask-item');

    const body = make('div', 'quiz-body');

    const q = make('span', 'q');
    q.textContent = item.text;
    body.appendChild(q);

    const state = make('span', 'pending');
    state.textContent = item.answer || 'AI 답변 기능은 아직 연결 전이에요';
    body.appendChild(state);

    const when = make('span', 'when');
    when.textContent = item.asked_at.replace('T', ' ');
    body.appendChild(when);

    const del = make('button', 'del');
    del.textContent = '×';
    del.setAttribute('aria-label', '삭제');
    del.addEventListener('click', () => removeAsk(item));

    li.append(body, del);
    list.appendChild(li);
  });
  $('#ask-empty').hidden = items.length > 0;
}

/* 하루 횟수가 언제 새로 시작되는지. 서버 시계로 정하고, 보여 주는 시각만
   보는 사람의 시간대로 바꾼다. */
function resetNote() {
  const left = usage.reset_at * 1000 - Date.now();
  if (!(left > 0)) return '곧 초기화';
  const clock = new Date(usage.reset_at * 1000).toLocaleTimeString('ko-KR',
    { hour: 'numeric', minute: '2-digit' });
  const minutes = Math.ceil(left / 60000);
  const hours = Math.floor(minutes / 60);
  const rest = hours ? `${hours}시간 ${minutes % 60}분` : `${minutes}분`;
  return `${clock} 초기화 (${rest} 남음)`;
}

function renderAskCount() {
  const used = usage.ask_used || 0;
  const limit = usage.ask_limit;      // 회원·관리자는 null (무제한)
  const el = $('#ask-count');

  el.textContent = usage.unlimited
    ? `오늘 질문 ${used}번 · 무제한`
    : (limit ? `오늘 질문 ${used} / ${limit}번 · ${resetNote()}`
      : `오늘 질문 ${used}번`);
  el.hidden = false;

  const full = limit != null && used >= limit;
  const btn = $('#ask-form .btn-add');
  btn.disabled = full;
  btn.textContent = full ? '오늘 질문을 다 썼어요' : '질문하기';
}

/* AI 질문 화면을 켜 둔 동안 남은 시간을 고치고, 시간이 되면 횟수를 새로 받는다 */
setInterval(async () => {
  if ($('#ask-count').hidden || !usage.ask_limit) return;
  if (usage.reset_at * 1000 <= Date.now()) {
    try {
      usage = await api('/api/usage');
    } catch (err) {
      return;   // 다음 차례에 다시 받는다
    }
  }
  renderAskCount();
}, 30000);

async function removeAsk(item) {
  try {
    const data = await api(`/api/asks/${item.id}`, 'DELETE');
    usage = data.usage;
    renderAsks(data.items);
  } catch (err) {
    showMsg($('#ask-msg'), err.message);
  }
}

$('#ask-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const text = $('#ask-text').value.trim();
  if (!text) {
    showMsg($('#ask-msg'), '질문을 입력해 주세요');
    return;   // 빈 칸이면 보내지 않는다 = 횟수도 안 오른다
  }
  const sendBtn = e.submitter || e.target.querySelector('[type="submit"]');
  if (sendBtn && sendBtn.disabled) return;      // 두 번 눌러도 한 번만 보낸다
  if (sendBtn) sendBtn.disabled = true;
  try {
    const data = await api('/api/asks', 'POST', { text });
    usage = data.usage;
    renderAsks(data.items);
    $('#ask-text').value = '';
    showMsg($('#ask-msg'), '');
  } catch (err) {
    showMsg($('#ask-msg'), err.message);
  } finally {
    if (sendBtn) sendBtn.disabled = false;
  }
});

/* ── 문제 풀기 / 문제 기록 ─────────────────────────────────
   두 화면이 같은 문제 목록을 본다. 틀리면 '오답'이 되어 복습 대상이 되고,
   복습 간격대로 다 맞히면 '다시 맞힘'으로 옮겨진다.               */

let quizData = { items: [], wrong: [], total: 0 };
let currentSubject = null;   // 지금 보고 있는 과목 (null 이면 과목 고르기)
let queue = [];        // 지금 푸는 문제들
let queueAt = 0;       // 몇 번째를 풀고 있는지
let graded = false;    // 이번 문제를 채점했는지
let grading = false;   // 채점 요청을 보내는 중인지 (두 번 누르기 막기)
let pendingStart = null;  // 문제 풀기 화면을 연 뒤 곧바로 풀 문제 { items, review }

let mySubjects = [];                  // 내 과목 목록 (사람마다 다름)
const SUBJECT_NAMES = {};             // id -> 이름

function rememberSubjects(list) {
  mySubjects = list || [];
  Object.keys(SUBJECT_NAMES).forEach((k) => delete SUBJECT_NAMES[k]);
  mySubjects.forEach((s) => { SUBJECT_NAMES[s.id] = s.name; });
}

async function loadQuiz(keepView) {
  try {
    const path = currentSubject ? `/api/quiz?subject=${currentSubject}` : '/api/quiz';
    quizData = await api(path);
    if (quizData.usage) usage = quizData.usage;
    renderQuiz();
    showMsg($('#quiz-msg'), '');
    if (pendingStart) {
      // 복습 시작·찾은 문제 풀기: 다 불러온 뒤에 시작한다. 예전에는 잠깐 기다렸다
      // 시작해서, 불러오기가 늦으면 풀기 화면이 열렸다가 바로 닫혔다.
      const { items, review } = pendingStart;
      pendingStart = null;
      startQuizIfAllowed(items, review);
    } else if (!keepView) {
      showQuizHome();
    }
  } catch (err) {
    showMsg($('#quiz-msg'), '문제를 불러오지 못했어요.');
  }
}

/* 과목마다 오늘 몇 번 남았는지 */
function subjectInfo(key) {
  const found = (usage.subjects || []).find((s) => s.id === key);
  return found || { used: 0, left: null, limit: null };
}

function subjectFull(key) {
  const info = subjectInfo(key);
  return !usage.unlimited && info.left === 0;
}

/* 이 문제를 지금 풀 수 있는가 — 주 과목이 막히면 보관 과목으로 넘어간다 */
function itemUsable(item) {
  const order = [item.main, item.subject].filter(
    (k, i, a) => k && a.indexOf(k) === i);
  return order.some((k) => !subjectFull(k));
}

function renderSubjects() {
  rememberSubjects(usage.subjects);
  fillFindWhere();
  const counts = (quizData.by_subject || {}).count || {};
  const list = $('#subject-list');
  list.textContent = '';

  mySubjects.forEach((s) => {
    const n = counts[s.id] || 0;
    const li = document.createElement('li');
    const btn = make('button', 'subject-card card');
    btn.style.setProperty('--accent', s.color || '#7c3aed');
    btn.dataset.subject = s.id;

    const name = make('span', 'subject-name');
    name.textContent = s.name;

    const info = make('span', 'subject-info');
    if (s.left === null) {
      info.textContent = `문제 ${n}개 · 무제한`;
    } else if (s.left === 0) {
      info.textContent = `문제 ${n}개 · 오늘 다 씀`;
      info.classList.add('full');
    } else {
      info.textContent = `문제 ${n}개 · 오늘 ${s.left}번 남음`;
    }

    const chev = make('span', 'chev');
    chev.textContent = '›';

    btn.append(name, info, chev);
    btn.addEventListener('click', () => go(`quiz/${s.id}`));
    li.appendChild(btn);
    list.appendChild(li);
  });
}

/* 화면 위쪽에 이 과목의 남은 횟수 */
function renderQuizLeft() {
  const el = $('#quiz-left');
  if ($('#panel-quiz').hidden || !currentSubject) { el.hidden = true; return; }

  const info = subjectInfo(currentSubject);
  if (!usage.unlimited && info.own_limit !== info.limit) {
    // 스스로 크게 잡아 두었지만 비회원이라 조여진 경우
    el.textContent = info.left
      ? `오늘 ${info.left}번 더 풀 수 있어요 (${info.used} / ${info.limit})`
        + ' · 회원이 되면 무제한'
      : `오늘은 다 풀었어요 (${info.used} / ${info.limit}) · 회원이 되면 무제한`;
    el.hidden = false;
    return;
  }
  if (usage.unlimited) {
    el.textContent = `오늘 ${info.used}번 풀었어요 · 무제한`;
  } else if (info.left === 0) {
    el.textContent = `오늘은 다 풀었어요 (${info.used} / ${info.limit})`;
  } else {
    el.textContent = `오늘 ${info.left}번 더 풀 수 있어요 (${info.used} / ${info.limit})`;
  }
  el.hidden = false;
}

/* 문제 추가 칸에 오늘 만들 수 있는 횟수 */
function renderMakeLeft() {
  const el = $('#make-left');
  const btn = $('#quiz-form .btn-sub');
  renderBulkLeft();
  const used = usage.make_used || 0;
  const limit = usage.make_limit;     // 회원·관리자는 null (무제한)

  if (limit == null) {
    el.textContent = used
      ? `오늘 ${used}개 만들었어요 · 만드는 건 제한이 없어요`
      : '문제는 얼마든지 만들 수 있어요';
    el.hidden = false;
    btn.disabled = false;
    btn.textContent = '추가';
    return;
  }
  const left = Math.max(0, limit - used);
  el.textContent = left
    ? `오늘 ${left}개 더 만들 수 있어요 (${used} / ${limit})`
    : `오늘은 다 만들었어요 (${used} / ${limit}) · 회원이 되면 무제한`;
  el.hidden = false;
  btn.disabled = !left;
  btn.textContent = left ? '추가' : '오늘 몫을 다 썼어요';
}

/* 여러 개 한 번에 넣을 때 남은 몫 */
function renderBulkLeft() {
  const el = $('#bulk-left');
  const btn = $('#bulk-add');
  if (!el || !btn) return;
  const limit = usage.make_limit;
  if (limit == null) {
    el.textContent = '넣는 개수에 제한이 없어요 (한 번에 100줄까지)';
    el.hidden = false;
    btn.disabled = false;
    return;
  }
  const left = Math.max(0, limit - (usage.make_used || 0));
  el.textContent = left
    ? `오늘 ${left}개까지 넣을 수 있어요 — 넘는 줄은 남겨 둘게요`
    : `오늘 몫을 다 썼어요 (${usage.make_used} / ${limit})`;
  el.hidden = false;
  btn.disabled = !left;
}

/* 홈 — 내 등급과 남은 기간 */
function renderTierChip() {
  const chip = $('#tier-chip');
  if (me.owner) {
    chip.textContent = '서버장';
    chip.className = 'tier-chip owner';
  } else if (me.admin) {
    chip.textContent = '관리자';
    chip.className = 'tier-chip admin';
  } else if (me.member) {
    const left = leftLabel(me.member_left);
    chip.textContent = left ? `회원 · ${left}` : '회원';
    chip.className = 'tier-chip member';
  } else {
    chip.textContent = me.member_until ? '비회원 · 기간 지남' : '비회원';
    chip.className = 'tier-chip guest';
  }
  chip.hidden = false;
}

/* 문제 넣는 방법 고르기 — 하나씩 / 여러 개 한 번에 */
document.querySelectorAll('.add-tab').forEach((tab) => {
  tab.addEventListener('click', () => {
    const many = tab.dataset.add === 'many';
    document.querySelectorAll('.add-tab').forEach((t) =>
      t.classList.toggle('on', t === tab));
    $('#quiz-form').hidden = many;
    $('#bulk-form').hidden = !many;
    renderMakeLeft();
  });
});

function bulkReport(data) {
  const msg = $('#bulk-msg');
  const bad = $('#bulk-bad');
  bad.textContent = '';

  const guessed = Object.entries(data.guessed_counts || {})
    .map(([name, n]) => `${name} ${n}개`).join(', ');
  showMsg(msg, data.added
    ? `${data.added}개를 넣었어요`
      + (guessed ? ` · 과목을 짐작했어요 (${guessed})` : '')
    : '넣은 문제가 없어요');

  (data.skipped || []).forEach((row) => {
    const li = document.createElement('li');
    li.textContent = (row.line ? `${row.line}번째 줄 — ` : '')
      + `${row.text} → ${row.why}`;
    bad.appendChild(li);
  });
  bad.hidden = !(data.skipped || []).length;
}

on('#bulk-form', 'submit', async (e) => {
  e.preventDefault();
  const box = $('#bulk-text');
  const btn = $('#bulk-add');
  if (!box.value.trim()) {
    showMsg($('#bulk-msg'), '넣을 문제를 적어 주세요');
    return;
  }
  btn.disabled = true;
  try {
    const data = await api('/api/quiz/bulk', 'POST',
                           { subject: currentSubject, text: box.value });
    quizData = data;
    if (data.usage) usage = data.usage;
    if (data.added) box.value = '';     // 넣은 것만 지운다
    bulkReport(data);
    renderQuiz();
  } catch (err) {
    if (err.data && err.data.skipped) bulkReport(err.data);   // 몇 번째 줄이 왜 안 됐는지
    showMsg($('#bulk-msg'), err.message);
  } finally {
    btn.disabled = false;
  }
});

function quizLimitReached() {
  return currentSubject ? subjectFull(currentSubject) : false;
}

/* 안내 글을 보여 준다. 잘 된 일("…했어요")은 초록색, 안 된 일은 분홍색으로.
   ok 를 주지 않으면 글을 보고 짐작한다 (예전에는 성공도 오류처럼 분홍색이었다). */
const OK_WORDS = /(했어요|었어요|였어요|됐어요|돼요|확인했|넣었|올렸|바꿨|지웠|내렸|복사했)/;
const BAD_WORDS = /(못|않|없어요|실패|틀렸|막혔|지났|이미|맞지|올바르지|너무|넘|모자라|필요|주세요$)/;
function showMsg(box, message, ok) {
  box.textContent = message;
  box.hidden = !message;
  const good = ok ?? (!!message && OK_WORDS.test(message) && !BAD_WORDS.test(message));
  box.classList.toggle('ok', !!good);
}

function renderQuiz() {
  const { items } = quizData;
  const full = quizLimitReached();
  renderSubjects();
  renderQuizLeft();
  renderMakeLeft();

  if (currentSubject) fillSubjectSelect($('#q-main'), '', '이 과목 그대로');
  $('#quiz-count').textContent = `문제 ${items.length}개`;
  $('#quiz-start').disabled = items.length === 0 || full;
  $('#quiz-start').textContent = full ? '오늘 다 씀' : '풀기 시작';
  $('#quiz-empty').hidden = items.length > 0;

  // 과목을 고르기 전에는 이 목록이 화면에 없다. 그런데도 그리면 문제가 많은
  // 사람은 500줄을 괜히 만들게 되어 (줄마다 과목 고르는 칸까지) 느려진다.
  if (currentSubject) {
    fillList($('#quiz-list'), items, true);
  } else {
    $('#quiz-list').textContent = '';
  }

  renderDone();
}

function daysUntil(day) {
  if (!day) return 0;
  const then = new Date(`${day}T00:00:00`);
  const now = new Date();
  now.setHours(0, 0, 0, 0);
  return Math.round((then - now) / 86400000);
}

/* 다음 복습일을 사람이 읽는 말로 */
function dueLabel(item) {
  const n = item.due_in;
  if (n <= 0) return '오늘 복습';
  if (n === 1) return '내일 복습';
  return `${n}일 뒤 복습`;
}

/* 문제 기록 위쪽 — 오늘 복습할 것 */
let wrongFilter = '';       // 문제 기록에서 보고 있는 과목 ('' = 전체)
let stateFilter = '';       // 상태 ('' = 전체 | wrong | fixed | clean)

const STATE_ORDER = ['wrong', 'fixed', 'clean'];

/* 푼 문제만 고른다 (문제 기록 화면이 보는 것) */
function doneItems() {
  return quizData.done || [];
}

function pickState(list) {
  return stateFilter ? list.filter((i) => i.state === stateFilter) : list;
}

function pickSubject(list) {
  return wrongFilter
    ? list.filter((i) => (i.main || i.subject) === wrongFilter)
    : list;
}

function filterWrong(list) {         // 복습에서도 고른 과목만 풀 수 있게
  return pickSubject(list);
}

/* 상태 고르기 — 오답 / 다시 맞힘 / 한 번에 맞힘 */
function renderStateFilter(counts) {
  const box = $('#state-filter');
  box.textContent = '';
  const 이름 = {};
  (quizData.states || []).forEach((st) => { 이름[st.key] = st.name; });

  const add = (key, label, n, cls) => {
    const li = document.createElement('li');
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = `chip-btn ${cls}` + (stateFilter === key ? ' on' : '');
    btn.textContent = `${label} ${n}`;
    btn.disabled = n === 0 && key !== '';
    btn.addEventListener('click', () => {
      stateFilter = key;
      renderDone();
    });
    li.appendChild(btn);
    box.appendChild(li);
  };

  add('', '전체', counts.all, 'st-all');
  STATE_ORDER.forEach((key) =>
    add(key, 이름[key] || key, counts[key] || 0, `st-${key}`));
}

/* 과목 고르기 — 지금 보고 있는 상태 안에서 */
function renderWrongFilter(list) {
  const box = $('#wrong-filter');
  box.textContent = '';

  const counts = {};
  list.forEach((w) => {
    const key = w.main || w.subject;
    counts[key] = (counts[key] || 0) + 1;
  });
  const keys = Object.keys(counts);
  box.hidden = keys.length < 2;         // 과목이 하나뿐이면 고를 것이 없다
  if (box.hidden) {
    wrongFilter = '';
    return;
  }
  if (wrongFilter && !counts[wrongFilter]) wrongFilter = '';

  const add = (key, label, n) => {
    const li = document.createElement('li');
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'chip-btn' + (wrongFilter === key ? ' on' : '');
    btn.textContent = `${label} ${n}`;
    btn.addEventListener('click', () => {
      wrongFilter = key;
      renderDone();
    });
    li.appendChild(btn);
    box.appendChild(li);
  };

  add('', '모든 과목', list.length);
  keys.sort((a, b) => counts[b] - counts[a])
      .forEach((k) => add(k, SUBJECT_NAMES[k] || '지운 과목', counts[k]));
}

/* 문제 기록 — 푼 문제를 상태·과목으로 나눠 본다 */
function renderDone() {
  const 전부 = doneItems();
  const counts = quizData.done_counts || { all: 0 };
  renderStateFilter(counts);

  const 상태고름 = pickState(전부);
  renderWrongFilter(상태고름);
  const 보일것 = pickSubject(상태고름);

  const due = filterWrong((quizData.review || {}).due || []);
  const 이과목 = wrongFilter ? `${SUBJECT_NAMES[wrongFilter] || ''} ` : '';

  $('#review-count').textContent = due.length
    ? `오늘 복습할 ${이과목}문제 ${due.length}개`
    : `오늘 복습할 ${이과목}문제가 없어요`;
  $('#review-sub').textContent = due.length
    ? '복습은 하루 횟수를 쓰지 않아요'
    : (counts.wrong ? '다음 복습일까지 기다리면 됩니다'
                    : '틀린 문제가 없어요');
  $('#review-start').disabled = due.length === 0;
  $('#review-start').textContent = due.length ? '복습 시작' : '복습 없음';

  const 상태이름 = stateFilter
    ? (quizData.states || []).find((s) => s.key === stateFilter)
    : null;
  $('#wrong-count').textContent =
    `${상태이름 ? 상태이름.name : '푼 문제'} ${보일것.length}개`
    + (보일것.length !== counts.all ? ` / 모두 ${counts.all}개` : '')
    + (counts.todo ? ` · 아직 안 푼 것 ${counts.todo}개` : '');

  $('#wrong-start').hidden = 보일것.length === 0;
  // 이 목록을 문제집으로 올리기 — 지금 보이는 것과 같은 목록이다.
  // 목록이 바뀌면 지난번에 올린 결과는 치운다.
  $('#wrong-share-box').hidden = 보일것.length === 0;
  $('#wrong-share-preview').hidden = true;
  showMsg($('#wrong-share-msg'), '');
  $('#wrong-share-count').textContent = 보일것.length > 100
    ? `지금 보이는 문제가 ${보일것.length}개예요. 한 문제집에는 100문제까지라, 상태나 과목으로 더 골라 주세요.`
    : `지금 보이는 ${보일것.length}문제를 올려요.`;
  $('#wrong-empty').hidden = counts.all > 0;
  fillList($('#wrong-list'), 보일것, false);

  const hint = $('#review-hint');
  const steps = ((quizData.review || {}).steps || []).join('일 · ');
  hint.textContent = counts.wrong
    ? `오답은 맞힐 때마다 ${steps}일 뒤로 멀어지고, 끝까지 맞히면 '다시 맞힘' 으로 옮겨집니다`
    : '';
  hint.hidden = !counts.wrong;
}

function fillList(list, items, withStat) {
  list.textContent = '';
  items.forEach((item) => {
    const li = make('li', 'quiz-item' + (item.wrong ? ' miss' : ''));

    const body = make('div', 'quiz-body');

    const q = make('span', 'q');
    q.textContent = item.question;
    body.appendChild(q);

    const a = make('span', 'a');
    const subject = SUBJECT_NAMES[item.subject];
    a.textContent = (withStat || !subject)
      ? `정답 ${item.answer}`
      : `${subject} · 정답 ${item.answer}`;   // 문제 기록은 과목이 섞여 있다
    body.appendChild(a);

    if (!withStat && item.state_name) {
      const tag = make('span', `state-tag st-${item.state}`);
      tag.textContent = item.state_name;
      body.appendChild(tag);
    }

    if (item.note) {
      const n = make('span', 'n');
      n.textContent = item.note;
      body.appendChild(n);
    }
    if (!withStat && item.state) {          // 문제 기록 — 상태와 복습
      const r = make('span', 'r' + (item.due_today ? ' now' : ''));
      r.textContent = [
        item.state === 'wrong' ? dueLabel(item) : null,
        item.state === 'wrong' ? `복습 ${item.stage} / ${item.steps}` : null,
        item.last_at ? `${item.last_at}에 품` : null,
        item.tries ? `${item.tries}번 풀어 ${item.misses}번 틀림` : null,
      ].filter(Boolean).join(' · ');
      body.appendChild(r);
    }
    if (withStat) {
      const pick = document.createElement('select');
      pick.setAttribute('aria-label', '주된 과목');
      mySubjects.forEach((sub) =>
        pick.appendChild(new Option(`주된 과목: ${sub.name}`, sub.id)));
      pick.value = item.main || item.subject;
      pick.addEventListener('change', async () => {
        try {
          const q = currentSubject ? `?subject=${currentSubject}` : '';
          quizData = await api(`/api/quiz/${item.id}${q}`, 'PATCH',
                               { main: pick.value });
          if (quizData.usage) usage = quizData.usage;
          renderQuiz();
        } catch (err) {
          showMsg($('#quiz-msg'), err.message);
        }
      });
      body.appendChild(pick);
    }
    if (withStat && item.tries) {
      const s = make('span', 'stat');
      s.textContent = `${item.tries}번 품 · ${item.misses}번 틀림`;
      body.appendChild(s);
    }

    const del = make('button', 'del');
    del.textContent = '×';
    del.setAttribute('aria-label', '삭제');
    del.addEventListener('click', () => removeQuiz(item));

    li.append(body, del);
    list.appendChild(li);
  });
}

async function removeQuiz(item) {
  const q = currentSubject ? `?subject=${currentSubject}` : '';
  try {
    quizData = await api(`/api/quiz/${item.id}${q}`, 'DELETE');
    if (quizData.usage) usage = quizData.usage;
    renderQuiz();
    showMsg($('#quiz-msg'), '');
  } catch (err) {
    showMsg($('#quiz-msg'), err.message);
  }
}

$('#quiz-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const sendBtn = e.submitter || e.target.querySelector('[type="submit"]');
  if (sendBtn && sendBtn.disabled) return;      // 두 번 눌러도 한 번만 보낸다
  if (sendBtn) sendBtn.disabled = true;
  try {
    quizData = await api('/api/quiz', 'POST', {
      subject: currentSubject,
      main: $('#q-main').value || null,
      question: $('#q-question').value.trim(),
      answer: $('#q-answer').value.trim(),
      note: $('#q-note').value.trim(),
    });
    ['#q-question', '#q-answer', '#q-note'].forEach((s) => { $(s).value = ''; });
    $('#q-question').focus();
    renderQuiz();
    showMsg($('#quiz-msg'), quizData.guessed
      ? `${quizData.guessed} 문제로 보여서 그 과목으로 세도록 해 뒀어요 `
        + '(아래에서 바꿀 수 있어요)'
      : '');
  } catch (err) {
    showMsg($('#quiz-msg'), err.message);
  } finally {
    if (sendBtn) sendBtn.disabled = false;
  }
});

/* 풀이 진행 */

/* 문제 풀기 안의 세 화면: 과목 고르기 / 그 과목 목록 / 풀이 중 */
/* ── 풀었던 문제 찾기 (문제 기록 화면) ──────────────────────
   문제가 쌓이면 목록을 눈으로 훑어서는 못 찾는다. 문제·정답·해설에서
   글자를 찾고, 최근에 푼 것을 위에 놓는다. 푼 문제가 모이는 문제 기록
   화면에 두고, '풀기' 를 누르면 문제 풀기 화면으로 가서 그 문제를 푼다. */

function fillFindWhere() {
  const sel = $('#find-where');
  const keep = sel.value;
  sel.textContent = '';
  sel.appendChild(new Option('모든 과목', ''));
  sel.appendChild(new Option('틀린 문제만', 'wrong'));
  mySubjects.forEach((s) => sel.appendChild(new Option(s.name, s.id)));
  sel.value = keep;
}

function foundRow(item) {
  const li = make('li', 'quiz-item' + (item.wrong ? ' miss' : ''));

  const body = make('div', 'quiz-body');

  const q = make('span', 'q');
  q.textContent = item.question;
  body.appendChild(q);

  const a = make('span', 'a');
  a.textContent = `${item.subject_name} · 정답 ${item.answer}`;
  body.appendChild(a);

  if (item.note) {
    const n = make('span', 'n');
    n.textContent = item.note;
    body.appendChild(n);
  }

  const 기록 = make('span', 'r');
  기록.textContent = [
    item.last_at ? `${item.last_at}에 품` : '아직 안 풀었어요',
    item.tries ? `${item.tries}번 풀어 ${item.misses || 0}번 틀림` : null,
    item.wrong ? '오답 (복습할 문제)' : null,
  ].filter(Boolean).join(' · ');
  body.appendChild(기록);

  li.appendChild(body);

  const 풀기 = document.createElement('button');
  풀기.type = 'button';
  풀기.className = 'btn-sub find-solve';
  풀기.textContent = '풀기';
  풀기.addEventListener('click', () => solveFound(item));
  li.appendChild(풀기);

  return li;
}

/* 찾은 문제 하나를 문제 풀기 화면에서 푼다. 오답이면 복습이라
   횟수를 쓰지 않는다 (서버가 다시 정한다). */
function solveFound(item) {
  currentSubject = null;
  pendingStart = { items: [item], review: !!item.wrong };
  go('quiz');                       // 문제를 다 불러오면 loadQuiz 가 시작한다
}

function renderFound(data) {
  const box = $('#find-result');
  const list = $('#find-list');
  list.textContent = '';
  data.items.forEach((item) => list.appendChild(foundRow(item)));

  const 무엇 = [data.q ? `'${data.q}'` : null,
                data.day ? `${data.day}에 푼 것` : null]
    .filter(Boolean).join(' · ') || '모든 문제';
  $('#find-count').textContent = data.total
    ? `${무엇} — ${data.total}개`
      + (data.more ? ` (${data.items.length}개만 보임)` : '')
    : `${무엇} — 없음`;
  $('#find-empty').hidden = data.total > 0;

  // 날짜를 안 적었을 때, 비슷한 문제도 함께 보여 준다
  const 비슷 = data.similar || [];
  const sbox = $('#similar-box');
  const slist = $('#similar-list');
  slist.textContent = '';
  비슷.forEach((item) => slist.appendChild(foundRow(item)));
  $('#similar-title').textContent = data.total
    ? `비슷한 문제 ${비슷.length}개`
    : `꼭 맞는 건 없지만, 비슷한 문제 ${비슷.length}개를 찾았어요`;
  sbox.hidden = 비슷.length === 0;

  box.hidden = false;
}

on('#find-form', 'submit', async (e) => {
  e.preventDefault();
  const word = $('#find-word').value.trim();
  const day = $('#find-day').value;
  const only = $('#find-where').value;
  if (!word && !day && !only) {
    showMsg($('#find-msg'), '찾을 낱말이나 날짜를 적어 주세요');
    return;
  }
  try {
    const q = new URLSearchParams();
    if (word) q.set('q', word);
    if (day) q.set('day', day);
    if (only) q.set('only', only);
    renderFound(await api(`/api/quiz/search?${q}`));
    showMsg($('#find-msg'), '');
  } catch (err) {
    showMsg($('#find-msg'), err.message);
  }
});

on('#find-clear', 'click', () => {
  $('#find-word').value = '';
  $('#find-day').value = '';
  $('#find-result').hidden = true;
});

function showQuizView(view) {
  $('#quiz-subjects').hidden = view !== 'subjects';
  $('#quiz-home').hidden = view !== 'home';
  $('#quiz-play').hidden = view !== 'play';

  if (view === 'subjects') loadBooks();     // 과목 고르는 화면 아래 공개 문제집
  if (view !== 'play') {                    // 다른 과목으로 오갈 때 지난 결과를 치운다
    $('#book-preview').hidden = true;
    showMsg($('#book-form-msg'), '');
    showMsg($('#bulk-msg'), '');
    $('#bulk-bad').hidden = true;
  }
}

/* ── 공개 문제집 ───────────────────────────────────────────
   내 과목의 문제를 올리면 모든 사람이 목록에서 보고 가져가 풀 수 있다.
   가져간 문제는 복사본이라 서로 영향이 없다. 목록에는 아이디만 보인다. */

let bookPage = { offset: 0, items: [] };   // 지금 목록에 보이는 문제집 (더 보기로 이어 붙임)
let bookTimer = null;
let bookOwner = '';                        // @아이디를 눌러 고른 사람 ('' = 모두)

/* 찾기 칸·고르기 칸에서 고른 것을 주소 뒤에 붙인다 */
function bookQuery(offset) {
  const params = new URLSearchParams({
    q: $('#book-q').value.trim(),
    level: $('#book-level').value,
    subject: $('#book-subject').value,
    sort: $('#book-sort').value,
    view: $('#book-view').value,
    owner: bookOwner,
    offset: String(offset),
  });
  return `/api/books?${params}`;
}

async function loadBooks(more) {
  const offset = more ? bookPage.items.length : 0;
  try {
    const data = await api(bookQuery(offset));
    bookPage = { offset, items: more ? bookPage.items.concat(data.items) : data.items };
    renderBooks(data);
  } catch (err) {
    showMsg($('#book-msg'), err.message);
  }
}

/* 고르기 칸 채우기 — 고른 값은 그대로 둔다 */
function fillBookChoices(data) {
  const level = $('#book-level');
  if (level.options.length === 1) {
    data.levels.forEach((lv) => level.appendChild(new Option(lv.name, lv.key)));
  }
  const subject = $('#book-subject');
  const picked = subject.value;
  subject.length = 1;
  data.subjects.forEach((name) => subject.appendChild(new Option(name, name)));
  if (picked && !data.subjects.includes(picked)) subject.appendChild(new Option(picked, picked));
  subject.value = picked;
  $('#book-view').querySelector('option[value="reported"]').hidden = !data.is_admin;
}

function renderBooks(data) {
  fillBookChoices(data);
  const list = $('#book-list');
  list.textContent = '';
  const items = bookPage.items;
  $('#book-empty').hidden = items.length > 0;
  $('#book-empty').textContent = ($('#book-q').value || $('#book-level').value
    || $('#book-subject').value || $('#book-view').value !== 'all' || bookOwner)
    ? '찾는 문제집이 없어요.' : '아직 올라온 문제집이 없어요.';
  $('#book-owner').hidden = !bookOwner;
  $('#book-owner-name').textContent = `@${bookOwner}님이 올린 문제집`;
  $('#book-total').textContent = `${data.total}개`;
  $('#book-total').hidden = !data.total;
  $('#book-more').hidden = !data.has_more;
  items.forEach((book) => list.appendChild(bookRow(book, data)));
}

function bookRow(book, data) {
  const li = make('li', 'card book-row' + (book.mine ? ' mine' : '')
                        + (book.hidden ? ' hidden-book' : ''));
  const title = make('p', 'book-title');
  title.textContent = book.title;
  if (book.by_teacher) {
    const badge = make('span', 'book-badge');
    badge.textContent = '선생님';
    title.prepend(badge);
  }
  const meta = make('p', 'book-meta');
  if (book.mine) {
    meta.append('내 문제집');
  } else {
    // @아이디를 누르면 그 사람이 올린 문제집만 본다 (아이디를 몰라도 찾게)
    const who = make('button', 'link-btn book-owner-link');
    who.type = 'button';
    who.textContent = `@${book.owner}`;
    who.title = '이 사람이 올린 문제집 보기';
    who.addEventListener('click', () => showOwnerBooks(book.owner));
    meta.append(who);
  }
  const rest = [
    book.subject_name, book.school, `${book.count}문제`,
    book.taken ? `${book.taken}명이 가져감` : null,
    book.updated_at ? `${book.updated_at.slice(0, 10)} 고침` : null,
  ].filter(Boolean).join(' · ');
  meta.append(` · ${rest}`);
  li.append(title, meta);

  const notes = [];
  if (!book.verified) notes.push('⚠️ 내용이 올릴 때와 달라졌어요(손상). 가져올 수 없어요.');
  if (book.hidden) notes.push(`🚫 신고가 ${data.hide_after}건 이상 쌓여 다른 사람에게는 안 보여요.`
    + ' 관리자가 확인하고 있어요.');
  if (book.can_manage && book.reports) {
    notes.push(`신고 ${book.reports}건`
      + (book.report_reasons && book.report_reasons.length
        ? ` — ${book.report_reasons.join(' / ')}` : ''));
  }
  notes.forEach((text) => {
    const p = make('p', 'book-bad');
    p.textContent = text;
    li.appendChild(p);
  });

  const preview = make('ol', 'book-preview');
  preview.hidden = true;
  const tools = make('div', 'book-tools');
  const button = (label, cls, handler) => {
    const b = make('button', `btn-sub${cls ? ` ${cls}` : ''}`);
    b.type = 'button';
    b.textContent = label;
    b.addEventListener('click', () => handler(b));
    tools.appendChild(b);
    return b;
  };

  button('미리 보기', '', (b) => toggleBookPreview(book, preview, b));
  if (!book.mine && book.verified && !book.hidden) {
    // 어느 과목에 넣을지 — 기본은 같은 이름 과목, 없으면 기타
    const where = document.createElement('select');
    where.className = 'book-where';
    const same = book.subject_name && book.subject_name !== '기타';
    where.appendChild(new Option(same ? `자동 (${book.subject_name} 또는 기타)` : '자동 (기타)', ''));
    mySubjects.forEach((sub) => where.appendChild(new Option(sub.name, sub.id)));
    tools.appendChild(where);
    button(book.taken_by_me ? '다시 가져오기' : '가져오기', '',
           (b) => takeBook(book, where.value, b));
  }
  if (book.mine) button('새 문제로 바꾸기', '', (b) => refreshBook(book, preview, b));
  if (!book.mine && !book.reported_by_me) button('신고', 'off', () => reportBook(book));
  if (!book.mine && book.reported_by_me) {
    const done = make('span', 'tiny-label');
    done.textContent = '신고함';
    tools.appendChild(done);
  }
  if (data.is_admin && book.reports) button('신고 지우기', '', () => clearBookReports(book));
  if (book.can_manage) button('내리기', 'off', () => removeBook(book));
  li.append(tools, preview);
  return li;
}

/* 문제 목록을 '1. 문제 → 정답 (해설)' 으로 채운다 */
function fillBookPreview(box, items) {
  box.textContent = '';
  items.forEach((item) => {
    const li = document.createElement('li');
    li.textContent = `${item.question} → ${item.answer}`
      + (item.note ? ` (${item.note})` : '');
    box.appendChild(li);
  });
  box.hidden = false;
}

async function toggleBookPreview(book, box, button) {
  if (!box.hidden) {
    box.hidden = true;
    button.textContent = '미리 보기';
    return;
  }
  try {
    const data = await api(`/api/books/${book.id}`);
    fillBookPreview(box, data.items);
    button.textContent = '접기';
  } catch (err) {
    showMsg($('#book-msg'), err.message);
  }
}

async function takeBook(book, subject, button) {
  button.disabled = true;
  try {
    const data = await api(`/api/books/${book.id}/take`, 'POST',
                           subject ? { subject } : {});
    let msg = `'${data.subject.name}'에 ${data.added}문제를 넣었어요.`;
    if (data.duplicate) msg += ` 이미 있던 ${data.duplicate}문제는 건너뛰었어요.`;
    if (data.no_room) msg += ` 자리가 모자라 ${data.no_room}문제는 넣지 못했어요.`;
    if (data.verified) msg += ' ✓ 빠짐없이 들어간 것을 확인했어요.';
    await loadBooks();
    showMsg($('#book-msg'), msg);
    await loadQuiz(true);           // 과목별 문제 수를 새로 센다
  } catch (err) {
    showMsg($('#book-msg'), err.message);
  } finally {
    button.disabled = false;
  }
}

async function refreshBook(book, preview, button) {
  const msg = `'${book.title}' 문제집을 지금 '${book.subject_name}' 과목의 문제로 바꿀까요?\n\n`
    + '가져간 사람 수는 그대로예요. 이미 가져간 사람의 문제는 바뀌지 않아요.';
  if (!window.confirm(msg)) return;
  button.disabled = true;
  try {
    const data = await api(`/api/books/${book.id}/refresh`, 'POST');
    await loadBooks();
    showMsg($('#book-msg'), `'${data.book.title}' 문제집을 ${data.book.count}문제로 바꿨어요. `
      + (data.book.verified ? '✓ 저장된 내용을 다시 읽어 확인했어요.' : ''));
  } catch (err) {
    showMsg($('#book-msg'), err.message);
  } finally {
    button.disabled = false;
  }
}

async function reportBook(book) {
  const reason = window.prompt(
    `'${book.title}' 문제집을 신고할까요?\n까닭을 적어 주세요 (안 적어도 돼요).`
    + `\n\n여러 사람이 신고하면 관리자가 확인할 때까지 목록에서 숨겨져요.`, '');
  if (reason === null) return;        // 취소
  try {
    const data = await api(`/api/books/${book.id}/report`, 'POST', { reason });
    await loadBooks();
    showMsg($('#book-msg'), data.hidden
      ? '신고했어요. 신고가 쌓여 관리자가 확인할 때까지 숨겨져요.'
      : '신고했어요. 관리자가 확인할게요.');
  } catch (err) {
    showMsg($('#book-msg'), err.message);
  }
}

async function clearBookReports(book) {
  if (!window.confirm(`'${book.title}' 문제집의 신고를 지울까요?\n문제가 없으면 다시 모두에게 보여요.`)) return;
  try {
    await api(`/api/books/${book.id}/clear-reports`, 'POST');
    await loadBooks();
    showMsg($('#book-msg'), '신고를 지웠어요');
  } catch (err) {
    showMsg($('#book-msg'), err.message);
  }
}

async function removeBook(book) {
  const msg = `'${book.title}' 문제집을 내릴까요?\n\n`
    + '이미 가져간 사람의 문제는 그대로 남아요.';
  if (!window.confirm(msg)) return;
  try {
    await api(`/api/books/${book.id}`, 'DELETE');
    await loadBooks();
    showMsg($('#book-msg'), '문제집을 내렸어요');
  } catch (err) {
    showMsg($('#book-msg'), err.message);
  }
}

function showOwnerBooks(owner) {
  bookOwner = owner;
  $('#book-view').value = 'all';
  loadBooks();
  $('#books-box').scrollIntoView({ block: 'start' });
}

on('#book-owner-clear', 'click', () => { bookOwner = ''; loadBooks(); });
on('#books-refresh', 'click', () => loadBooks());
on('#book-more', 'click', () => loadBooks(true));
on('#book-filter', 'submit', (e) => { e.preventDefault(); loadBooks(); });
['#book-level', '#book-subject', '#book-sort', '#book-view'].forEach((sel) => {
  on(sel, 'change', () => loadBooks());
});
on('#book-q', 'input', () => {        // 글자를 칠 때마다가 아니라 잠깐 멈추면 찾는다
  clearTimeout(bookTimer);
  bookTimer = setTimeout(() => loadBooks(), 300);
});

/* 문제 기록에서 지금 보고 있는 목록을 문제집으로 올린다 */
on('#wrong-share-form', 'submit', async (e) => {
  e.preventDefault();
  const items = pickSubject(pickState(doneItems()));
  const btn = e.target.querySelector('button[type="submit"]');
  if (btn.disabled) return;
  btn.disabled = true;
  try {
    const data = await api('/api/books', 'POST', {
      items: items.map((i) => i.id), title: $('#wrong-share-title').value.trim(),
    });
    $('#wrong-share-title').value = '';
    showMsg($('#wrong-share-msg'),
      `'${data.book.title}' 문제집을 올렸어요 (${data.book.count}문제). `
      + (data.book.verified ? '✓ 저장된 내용을 다시 읽어 원본과 같은 것을 확인했어요. ' : '')
      + '아래에서 올라간 문제를 눈으로도 확인해 보세요.');
    fillBookPreview($('#wrong-share-preview'), data.book.items);
  } catch (err) {
    showMsg($('#wrong-share-msg'), err.message);
  } finally {
    btn.disabled = false;
  }
});

on('#book-form', 'submit', async (e) => {
  e.preventDefault();
  const btn = e.target.querySelector('button[type="submit"]');
  btn.disabled = true;
  try {
    const data = await api('/api/books', 'POST', {
      subject: currentSubject, title: $('#book-title').value.trim(),
    });
    $('#book-form').reset();
    showMsg($('#book-form-msg'),
      `'${data.book.title}' 문제집을 올렸어요 (${data.book.count}문제). `
      + (data.book.verified ? '✓ 저장된 내용을 다시 읽어 원본과 같은 것을 확인했어요. ' : '')
      + '아래에서 올라간 문제를 눈으로도 확인해 보세요.');
    fillBookPreview($('#book-preview'), data.book.items);
  } catch (err) {
    showMsg($('#book-form-msg'), err.message);
  } finally {
    btn.disabled = false;
  }
});

function showQuizHome() {
  showQuizView(currentSubject ? 'home' : 'subjects');
}

$('#quiz-back').addEventListener('click', () => go('quiz'));

function startQuiz(items) {
  if (!items.length) return;
  queue = items.slice();
  queueAt = 0;
  showQuizView('play');
  showQuestion();
}

function showQuestion() {
  const item = queue[queueAt];
  graded = false;
  $('#play-step').textContent = `${queueAt + 1} / ${queue.length}`;
  $('#play-q').textContent = item.question;
  $('#play-input').value = '';
  $('#play-input').disabled = false;
  $('#play-result').hidden = true;
  $('#play-check').textContent = '채점하기';
  $('#play-input').focus();
}

async function checkAnswer() {
  if (grading) return;              // 두 번 눌러도 한 번만 채점한다
  const item = queue[queueAt];
  const box = $('#play-result');
  grading = true;
  $('#play-check').disabled = true;
  try {
    const res = await api(`/api/quiz/${item.id}/grade`, 'POST',
                          { given: $('#play-input').value });
    quizData = res.quiz;
    usage = res.usage;
    renderQuizLeft();

    box.textContent = '';
    box.className = 'play-result ' + (res.correct ? 'right' : 'wrong');
    const mark = make('p', 'mark');
    mark.textContent = res.correct ? '정답이에요!' : '틀렸어요';
    box.appendChild(mark);

    if (!res.correct) {
      const ans = make('p', 'ans');
      ans.textContent = `정답: ${res.answer}`;
      box.appendChild(ans);
    }
    if (res.charged && res.charged.name) {
      const who = make('p', 'note');
      who.textContent = `${res.charged.name} 횟수 1회 사용`;
      box.appendChild(who);
    }
    if (res.plan_done) {
      const p = make('p', 'note');
      p.textContent = `계획 '${res.plan_done}' 을(를) 해냈어요`;
      box.appendChild(p);
    }
    if (res.review) {          // 복습으로 푼 문제 — 다음에 언제 볼지 알려 준다
      const next = make('p', 'note');
      if (res.graduated) {
        next.textContent = '다 외웠어요! 오답에서 빠지고 다시 맞힘으로 옮겨집니다';
      } else if (res.correct) {
        const days = daysUntil(res.due);
        next.textContent = `복습 ${res.stage} / ${res.steps} · `
          + (days > 0 ? `${days}일 뒤에 다시 볼게요` : '오늘 다시 볼게요');
      } else {
        next.textContent = '복습을 처음부터 다시 해요 (횟수는 안 써요)';
      }
      box.appendChild(next);
    }
    if (res.note) {
      const note = make('p', 'note');
      note.textContent = res.note;
      box.appendChild(note);
    }
    box.hidden = false;

    graded = true;
    $('#play-input').disabled = true;
    $('#play-check').textContent =
      queueAt + 1 < queue.length ? '다음 문제' : '끝내기';
  } catch (err) {
    // 하루 한도를 다 쓴 경우 등 — 풀이를 멈추고 목록으로 돌아간다
    await loadQuiz();
    showMsg($('#quiz-msg'), err.message);
  } finally {
    grading = false;
    $('#play-check').disabled = false;
  }
}

$('#play-check').addEventListener('click', () => {
  if (!graded) {
    checkAnswer();
  } else if (queueAt + 1 < queue.length) {
    queueAt += 1;
    showQuestion();
  } else {
    finishQuiz();
  }
});

$('#play-input').addEventListener('keydown', (e) => {
  if (e.key === 'Enter') { e.preventDefault(); $('#play-check').click(); }
});

function finishQuiz() {
  showQuizHome();
  renderQuiz();
}

function startQuizIfAllowed(items, review) {
  // 오늘 한도를 다 쓴 과목의 문제는 빼고 푼다.
  // 복습은 횟수를 쓰지 않으므로 거르지 않는다.
  const usable = review ? items : items.filter(itemUsable);
  if (!usable.length) {
    showMsg($('#quiz-msg'), '오늘은 다 풀었어요. 내일 다시 시도해 주세요');
    return;
  }
  showMsg($('#quiz-msg'), review
    ? '복습은 오늘 횟수에 들어가지 않아요'
    : '');
  startQuiz(usable);
}

$('#play-quit').addEventListener('click', finishQuiz);
$('#quiz-start').addEventListener('click', () => startQuizIfAllowed(quizData.items));
function startReview(items) {
  // 오답은 과목이 섞여 있으므로, 문제 풀기 화면에서 그대로 이어 푼다
  currentSubject = null;
  pendingStart = { items: items.slice(), review: true };
  go('quiz');                       // 문제를 다 불러오면 loadQuiz 가 시작한다
}

on('#review-start', 'click', () =>
  startReview(filterWrong((quizData.review || {}).due || [])));
on('#wrong-start', 'click', () =>
  startReview(pickSubject(pickState(doneItems()))));

/* ── 학습 계획 ─────────────────────────────────────────── */

function showPlanError(message) {
  const box = $('#plan-msg');
  box.textContent = message;
  box.hidden = !message;
}

async function loadPlans() {
  try {
    // 계획에 과목을 붙이려면 과목 목록이 있어야 한다 (문제 풀기를 아직 안
    // 열었으면 비어 있으므로 여기서 한 번 받아 둔다)
    if (!mySubjects.length) {
      const subs = await api('/api/subjects');
      rememberSubjects(subs.items);
      if (subs.usage) usage = subs.usage;
    }
    renderPlans(await api('/api/plans'));
    showPlanError('');
  } catch (err) {
    showPlanError('계획을 불러오지 못했어요. 서버가 켜져 있는지 확인해 주세요.');
  }
  loadStats();
}

/* ── 시험까지 계획 짜 주기 ─────────────────────────────────
   약한 과목(정답률이 낮고 오답이 많은 과목)에 시간을 더 준다. 시험일까지
   되풀이되는 시간표를 만들고, 시험이 지나면 저절로 사라진다.        */

on('#auto-clear', 'click', async () => {
  if (!confirm('자동으로 짠 계획을 지울까요? 직접 적은 계획은 그대로 둡니다.')) {
    return;
  }
  try {
    const data = await api('/api/plans/auto', 'DELETE');
    renderPlans(data);
    showMsg($('#auto-msg'), data.removed
      ? `${data.removed}개를 지웠어요` : '지울 것이 없었어요');
  } catch (err) {
    showMsg($('#auto-msg'), err.message);
  }
});

/* ── 공부 기록 ─────────────────────────────────────────────
   학습 계획 화면 아래에 함께 둔다. 계획을 세우는 자리에서 지난 기록을
   보는 것이 자연스럽기 때문.                                    */

function statTile(label, value, unit) {
  const box = make('div', 'tile');
  const n = document.createElement('strong');
  n.textContent = value;
  if (unit) {
    const u = document.createElement('small');
    u.textContent = unit;
    n.appendChild(u);
  }
  box.appendChild(n);
  const l = document.createElement('span');
  l.textContent = label;
  box.appendChild(l);
  return box;
}

function renderStatToday(data) {
  const row = $('#stat-today');
  row.textContent = '';
  const t = data.today;
  const 분 = t.minutes || 0;
  const 시간 = 분 >= 60
    ? [Math.floor(분 / 60) + (분 % 60 ? `:${String(분 % 60).padStart(2, '0')}` : ''),
       분 % 60 ? '' : '시간']
    : [분, '분'];
  [['오늘 푼 문제', t.solved, '개'],
   ['맞힌 문제', t.correct, '개'],
   ['복습', t.reviewed, '개'],
   ['해낸 계획', t.planned, '개'],
   ['공부한 시간', 시간[0], 시간[1]]].forEach(([label, v, unit]) =>
    row.appendChild(statTile(label, v, unit)));

  const streak = $('#stat-streak');
  streak.textContent = data.streak > 1
    ? `${data.streak}일 이어서 공부하고 있어요`
    : (data.streak === 1 ? '오늘도 공부했어요' : '오늘 아직 시작하지 않았어요');
}

function renderStatBars(data) {
  const list = $('#stat-bars');
  list.textContent = '';
  const top = Math.max(1, ...data.bars.map((b) => b.solved));

  data.bars.forEach((b, i) => {
    const li = make('li', 'bar' + (i === data.bars.length - 1 ? ' today' : ''));
    li.title = `${b.date} · ${b.solved}문제 중 ${b.correct}개 정답`;

    const stack = make('span', 'bar-stack');
    stack.style.height = `${Math.round(b.solved / top * 100)}%`;

    const good = make('span', 'bar-good');
    good.style.height = b.solved
      ? `${Math.round(b.correct / b.solved * 100)}%` : '0%';
    stack.appendChild(good);
    li.appendChild(stack);

    const day = document.createElement('small');
    day.textContent = Number(b.date.slice(8, 10));
    li.appendChild(day);
    list.appendChild(li);
  });

  const w = data.week;
  const 주분 = w.minutes || 0;
  const 주시간 = 주분 >= 60
    ? `${Math.floor(주분 / 60)}시간 ${주분 % 60 ? `${주분 % 60}분` : ''}`.trim()
    : `${주분}분`;
  $('#stat-week').textContent = w.solved
    ? `최근 7일 ${w.solved}문제 · 정답률 ${data.week_rate}%`
      + (주분 ? ` · 공부 ${주시간}` : '')
      + (w.asked ? ` · 질문 ${w.asked}번` : '')
    : '최근 7일 동안 아직 푼 문제가 없어요';
}

function renderStatSubjects(data) {
  const card = $('#stat-subject-card');
  const list = $('#stat-subjects');
  list.textContent = '';
  card.hidden = !data.subjects.length;
  $('#stat-range').textContent = `최근 ${data.range}일`;

  data.subjects.forEach((sub) => {
    const li = document.createElement('li');

    const name = make('span', 'sub-name');
    name.textContent = sub.name;
    li.appendChild(name);

    const track = make('span', 'sub-track');
    const fill = make('span', 'sub-fill' + (sub.rate < 60 ? ' weak' : ''));
    fill.style.width = `${sub.rate}%`;
    track.appendChild(fill);
    li.appendChild(track);

    const num = make('span', 'sub-num');
    num.textContent = `${sub.rate}% (${sub.correct}/${sub.solved})`;
    li.appendChild(num);

    list.appendChild(li);
  });
}

async function loadStats() {
  try {
    const data = await api('/api/stats');
    const empty = !data.month.solved && !data.month.made && !data.month.asked;
    $('#stat-empty').hidden = !empty;
    renderStatToday(data);
    renderStatBars(data);
    renderStatSubjects(data);
  } catch (err) {
    // 기록을 못 불러와도 계획 화면은 그대로 쓸 수 있게 조용히 넘어간다
  }
}

function fillRepeatSelect(list) {
  const sel = $('#plan-repeat');
  const keep = sel.value;
  sel.textContent = '';
  (list || []).forEach((r) => sel.appendChild(new Option(r.name, r.key)));
  sel.value = keep;
}

function renderPlans({ exam, items, repeats }) {
  renderDday(exam);
  fillSubjectSelect($('#plan-subject'), $('#plan-subject').value, '과목 (선택 안 함)');
  fillRepeatSelect(repeats);

  const list = $('#plan-list');
  list.textContent = '';

  // 시간 순으로 늘어놓고, 끝낸 것만 맨 아래로 모은다
  const todo = items.filter((i) => !i.done_at);
  const done = items.filter((i) => i.done_at);

  todo.forEach((item) => list.appendChild(planRow(item)));

  if (done.length) {
    list.appendChild(doneHeading(done.length));
    done.forEach((item) => list.appendChild(planRow(item)));
  }

  $('#plan-empty').hidden = items.length > 0;

  // 시험일 칸을 채운다. 다만 지금 적고 있는 중이면(칸에 커서가 있으면)
  // 덮어쓰지 않는다 — 시간 재기 등으로 다시 그릴 때 적던 것이 지워졌다.
  const typing = [$('#exam-title'), $('#exam-date')].includes(document.activeElement);
  if (exam && !typing) {
    $('#exam-title').value = exam.title || '';
    $('#exam-date').value = exam.date || '';
  }
}

function doneHeading(count) {
  const li = make('li', 'group done-group');
  li.textContent = `완료 ${count}개`;
  return li;
}

function renderDday(exam) {
  const el = $('#dday');

  if (!exam || exam.days_left === undefined) {
    el.hidden = true;
    return;
  }
  const d = exam.days_left;
  const label = d > 0 ? `D-${d}` : d === 0 ? 'D-DAY' : `D+${-d}`;
  el.textContent = `${exam.title} ${label}`;
  el.hidden = false;
}

/* ── 공부 시간 재기 ─────────────────────────────────────────
   시험 계획을 짠 뒤에만 나온다. 계획에 적힌 시간을 채우면 저절로 체크된다. */

let 재는중 = null;      // { id, 시작, 그리기 } — 한 번에 하나만 잰다

function 분초(초) {
  const m = Math.floor(초 / 60);
  const s = 초 % 60;
  return `${m}:${String(s).padStart(2, '0')}`;
}

function spentLabel(item) {
  const 한것 = item.spent_today || 0;
  const 할것 = item.minutes || 0;
  if (!할것) return 한것 ? `${한것}분 했어요` : '';
  return `${한것} / ${할것}분`;
}

function timerRow(item) {
  const box = make('div', 'timer-row');

  const 글 = make('span', 'timer-text');
  글.textContent = spentLabel(item);
  box.appendChild(글);

  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'timer-btn';
  const 이것재는중 = 재는중 && 재는중.id === item.id;
  btn.textContent = 이것재는중 ? '■ 그만' : '▶ 시간 재기';
  if (이것재는중) btn.classList.add('on');
  btn.addEventListener('click', (e) => {
    e.stopPropagation();
    if (재는중 && 재는중.id === item.id) 시간멈추기();
    else 시간재기(item);
  });
  box.appendChild(btn);

  if (이것재는중) {
    재는중.그리기 = (초) => {
      글.textContent = `재는 중 ${분초(초)}`
        + (item.minutes ? ` · 목표 ${item.minutes}분` : '');
    };
    재는중.그리기(Math.round((Date.now() - 재는중.시작) / 1000));
  }
  return box;
}

function 시간재기(item) {
  if (재는중) 시간멈추기();
  재는중 = { id: item.id, 시작: Date.now(), 그리기: null };
  재는중.박자 = setInterval(() => {
    if (재는중 && 재는중.그리기) {
      재는중.그리기(Math.round((Date.now() - 재는중.시작) / 1000));
    }
  }, 1000);
  loadPlans();
}

async function 시간멈추기() {
  if (!재는중) return;
  const { id, 시작, 박자 } = 재는중;
  clearInterval(박자);
  재는중 = null;
  const 분 = Math.floor((Date.now() - 시작) / 60000);
  if (분 < 1) {
    showPlanError('1분이 안 되어 적지 않았어요');
    loadPlans();
    return;
  }
  try {
    const data = await api(`/api/plans/${id}/spend`, 'POST', { minutes: 분 });
    renderPlans(data);
    loadStats();
    showPlanError(data.filled
      ? `${분}분 했어요. '${data.text}' 을(를) 다 채웠습니다`
      : `${분}분 적었어요 (오늘 모두 ${data.spent_today}분)`);
  } catch (err) {
    showPlanError(err.message);
  }
}

function planRow(item) {
  const li = make('li', 'plan-item' + (item.done_at ? ' done' : ''));

  const check = make('button', 'check');
  check.textContent = '✓';
  check.setAttribute('aria-label', item.done_at ? '완료 취소' : '완료로 표시');
  check.addEventListener('click', () => toggle(item));

  const body = make('div', 'plan-body');

  const text = make('span', 'text');
  text.textContent = item.text;          // 사용자가 쓴 글자는 그대로 넣는다
  body.appendChild(text);

  const when = whenLabel(item);
  if (when) body.appendChild(when);

  if (item.auto) {
    const tag = make('span', 'plan-auto');
    tag.textContent = '자동';
    body.appendChild(tag);

    // 시험 계획에만 시간 재기를 붙인다. 계획한 시간과 실제를 견주기 위한 것.
    body.appendChild(timerRow(item));
  }

  if (item.repeat_name) {
    const rep = make('span', 'plan-repeat');
    rep.textContent = item.weekday_name
      ? `매주 ${item.weekday_name}요일` : item.repeat_name;
    body.appendChild(rep);
  }

  if (item.subject_name) {
    const go2 = document.createElement('button');
    go2.type = 'button';
    go2.className = 'plan-go';
    go2.textContent = `${item.subject_name} 풀러 가기 ›`;
    go2.addEventListener('click', (e) => {
      e.stopPropagation();
      go(`quiz/${item.subject}`);
    });
    body.appendChild(go2);
  }

  const del = make('button', 'del');
  del.textContent = '×';
  del.setAttribute('aria-label', '삭제');
  del.addEventListener('click', () => remove(item));

  li.append(check, body, del);
  return li;
}

function whenLabel(item) {
  if (!item.time) return null;           // 날짜는 묶음 제목에 이미 있다
  const el = make('span', 'when');
  el.textContent = item.end ? `${item.time} – ${item.end}` : item.time;
  return el;
}

async function toggle(item) {
  try {
    renderPlans(await api(`/api/plans/${item.id}`, 'PATCH',
                          { done: !item.done_at }));
    showPlanError('');
  } catch (err) {
    showPlanError(err.message);
  }
}

async function remove(item) {
  try {
    renderPlans(await api(`/api/plans/${item.id}`, 'DELETE'));
    showPlanError('');
  } catch (err) {
    showPlanError(err.message);
  }
}

$('#plan-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const text = $('#plan-text').value.trim();
  if (!text) return;
  const sendBtn = e.submitter || e.target.querySelector('[type="submit"]');
  if (sendBtn && sendBtn.disabled) return;      // 두 번 눌러도 한 번만 보낸다
  if (sendBtn) sendBtn.disabled = true;
  try {
    renderPlans(await api('/api/plans', 'POST', {
      text,
      time: $('#plan-time').value || null,
      end: $('#plan-end').value || null,
      subject: $('#plan-subject').value || null,
      repeat: $('#plan-repeat').value || '',
    }));
    // 시간은 남겨 둔다 — 이어지는 계획을 적을 때 편하다
    $('#plan-text').value = '';
    $('#plan-text').focus();
    showPlanError('');
  } catch (err) {
    showPlanError(err.message);
  } finally {
    if (sendBtn) sendBtn.disabled = false;
  }
});

/* ── 시각 고르기 (오전·오후 / 시 / 분) ─────────────────────
   시계 모양 고르개는 눌러 돌리기가 번거로워서, 목록에서 고르게 한다. */

function fillClockPick() {
  const 시 = $('#auto-hour');
  const 분 = $('#auto-min');
  if (!시 || 시.options.length) return;        // 한 번만 채운다
  for (let i = 1; i <= 12; i += 1) 시.appendChild(new Option(i, i));
  for (let i = 0; i < 60; i += 5) {
    분.appendChild(new Option(String(i).padStart(2, '0'), i));
  }
  시.value = 7;        // 오후 7시
  분.value = 0;
}

/* 고른 것을 서버가 아는 꼴(HH:MM)로 */
function pickedClock() {
  let 시 = Number($('#auto-hour').value || 7);
  const 분 = Number($('#auto-min').value || 0);
  if ($('#auto-ampm').value === 'pm' && 시 !== 12) 시 += 12;
  if ($('#auto-ampm').value === 'am' && 시 === 12) 시 = 0;
  return `${String(시).padStart(2, '0')}:${String(분).padStart(2, '0')}`;
}

/* ── 어떤 과목을 몇 분씩 ─────────────────────────────────
   과목을 하나씩 넣고 빼는 방식. 처음에는 약한 과목 위주로 채워 두고,
   마음에 안 들면 빼거나 다른 과목을 넣으면 된다.                 */

let 넣은과목 = [];        // [{id, name, minutes, rate}]
let 모든과목 = [];        // 고를 수 있는 과목 전부

/* 시간·분 고르개를 채운다 */
function fillHourMin(시, 분, 기본시, 기본분) {
  if (!시 || !분 || 시.options.length) return;
  for (let i = 0; i <= 12; i += 1) 시.appendChild(new Option(i, i));
  for (let i = 0; i < 60; i += 5) {
    분.appendChild(new Option(String(i).padStart(2, '0'), i));
  }
  시.value = 기본시 || 0;
  분.value = 기본분 || 0;
}

function fillDayPick() {
  fillHourMin($('#auto-hours'), $('#auto-mins'), 2, 0);     // 하루 2시간
  fillHourMin($('#share-hours'), $('#share-mins'), 0, 30);  // 과목 30분
}

function pickedDayMinutes() {
  return Number($('#auto-hours').value || 0) * 60
    + Number($('#auto-mins').value || 0);
}

/* 띄어쓰기와 대소문자를 무시하고 견준다 */
function 같은이름(a, b) {
  return (a || '').replace(/\s/g, '').toLowerCase()
    === (b || '').replace(/\s/g, '').toLowerCase();
}

function renderShareList() {
  const list = $('#share-list');
  list.textContent = '';

  넣은과목.forEach((sub) => {
    const li = document.createElement('li');

    const name = make('span', 'share-name');
    name.textContent = sub.name;
    li.appendChild(name);

    const rate = make('span', 'share-rate');
    rate.textContent = sub.rate === null || sub.rate === undefined
      ? '아직 안 풂' : `정답률 ${sub.rate}%`;
    li.appendChild(rate);

    // 시간·분을 따로 고른다
    const 때 = make('div', 'share-time');
    const 시 = document.createElement('select');
    시.setAttribute('aria-label', `${sub.name} 시간`);
    const 분 = document.createElement('select');
    분.setAttribute('aria-label', `${sub.name} 분`);
    fillHourMin(시, 분, Math.floor(sub.minutes / 60),
                (Math.round((sub.minutes % 60) / 5) * 5) % 60);
    const 고침 = () => {
      sub.minutes = Number(시.value) * 60 + Number(분.value);
      renderShareSum();
    };
    시.addEventListener('change', 고침);
    분.addEventListener('change', 고침);
    const 시글 = make('span', 'pick-unit');
    시글.textContent = '시간';
    const 분글 = make('span', 'pick-unit');
    분글.textContent = '분';
    때.append(시, 시글, 분, 분글);
    li.appendChild(때);

    const del = document.createElement('button');
    del.type = 'button';
    del.className = 'del';
    del.textContent = '×';
    del.setAttribute('aria-label', `${sub.name} 빼기`);
    del.addEventListener('click', () => {
      넣은과목 = 넣은과목.filter((x) => x.id !== sub.id);
      renderShareList();
          renderShareSum();
    });
    li.appendChild(del);

    list.appendChild(li);
  });

  $('#share-empty').hidden = 넣은과목.length > 0;
}

function shareValues() {
  const 몫 = {};
  넣은과목.forEach((x) => { if (x.minutes > 0) 몫[x.id] = x.minutes; });
  return 몫;
}

function renderShareSum() {
  const 합 = 넣은과목.reduce((a, b) => a + (b.minutes || 0), 0);
  const 시간 = 합 >= 60
    ? `${Math.floor(합 / 60)}시간 ${합 % 60 ? `${합 % 60}분` : ''}`.trim()
    : `${합}분`;
  $('#share-sum').textContent = 합
    ? `모두 ${시간} · 과목 ${넣은과목.filter((x) => x.minutes > 0).length}개`
    : '적어도 한 과목은 시간을 주세요';
}

let 추천 = [];            // 서버가 골라 준 것 ('추천대로 채우기' 에 쓴다)

/* 목록은 비어 있는 채로 시작한다. 무엇을 할지는 사람이 넣는다. */
function renderShare(data) {
  모든과목 = [...data.items, ...data.rest]
    .map((x) => ({ id: x.id, name: x.name, rate: x.rate }));
  추천 = data.items.map((x) => ({ id: x.id, name: x.name,
                                  rate: x.rate, minutes: x.minutes }));
  renderShareList();
  renderShareSum();
}

async function loadShare(채울까) {
  const 하루 = pickedDayMinutes();
  if (하루 < 20) {
    showMsg($('#auto-msg'), '하루 공부 시간은 20분 이상으로 정해 주세요');
    return;
  }
  try {
    const data = await api(`/api/plans/auto/suggest?minutes=${하루}`);
    const 두던것 = 넣은과목;
    renderShare(data);
    // 하루 시간만 바꿨을 때는 넣어 둔 것을 그대로 둔다
    넣은과목 = 채울까 ? 추천.map((x) => ({ ...x })) : 두던것;
    renderShareList();
      renderShareSum();
    showMsg($('#auto-msg'), '');
  } catch (err) {
    showMsg($('#auto-msg'), err.message);
  }
}

function 과목넣기(과목, 분) {
  넣은과목.push({ ...과목, minutes: 분 });
  $('#share-pick').value = '';
  renderShareList();
  renderShareSum();
}

async function 써서넣기() {
  const 쓴것 = $('#share-pick').value.trim();
  if (!쓴것) {
    showMsg($('#auto-msg'), '과목 이름을 적어 주세요');
    return;
  }
  const 분 = Number($('#share-hours').value) * 60
    + Number($('#share-mins').value);
  if (분 < 5) {
    showMsg($('#auto-msg'), '한 과목은 5분 이상으로 정해 주세요');
    return;
  }

  if (넣은과목.some((x) => 같은이름(x.name, 쓴것))) {
    showMsg($('#auto-msg'), `'${쓴것}' 은(는) 이미 넣었어요`);
    return;
  }
  const 있는것 = 모든과목.find((x) => 같은이름(x.name, 쓴것));
  if (있는것) {
    과목넣기(있는것, 분);
    showMsg($('#auto-msg'), '');
    return;
  }

  // 없는 이름이면 새 과목으로 만들지 물어본다
  if (!confirm(`'${쓴것}' 과목이 없어요. 새로 만들까요?`)) return;
  try {
    const data = await api('/api/subjects', 'POST', { name: 쓴것 });
    const 새것 = data.items.find((x) => 같은이름(x.name, 쓴것));
    if (!새것) throw new Error('과목을 만들지 못했어요');
    rememberSubjects(data.items);
    모든과목.push({ id: 새것.id, name: 새것.name, rate: null });
    과목넣기({ id: 새것.id, name: 새것.name, rate: null }, 분);
    showMsg($('#auto-msg'), `'${새것.name}' 과목을 새로 만들었어요`);
  } catch (err) {
    showMsg($('#auto-msg'), err.message);
  }
}

on('#share-add', 'click', 써서넣기);
on('#share-pick', 'keydown', (e) => {
  if (e.key === 'Enter') { e.preventDefault(); 써서넣기(); }
});

on('#auto-hours', 'change', () => loadShare(false));
on('#auto-mins', 'change', () => loadShare(false));
on('#share-reset', 'click', () => loadShare(true));
on('#exam-card', 'toggle', (e) => {
  if (e.target.open) {
    fillClockPick();
    fillDayPick();
    if (!모든과목.length) loadShare(false);
  }
});

/* 시험일을 정하면서 계획까지 한 번에 짠다.
   따로 두었더니 시험일만 정하고 계획 짜기를 잊는 일이 생겼다. */

on('#exam-plan', 'change', (e) => {
  $('#exam-plan-box').hidden = !e.target.checked;
});

$('#exam-save').addEventListener('click', async (e) => {
  const btn = e.currentTarget;
  const 날 = $('#exam-date').value;
  const 계획도 = $('#exam-plan').checked;
  btn.disabled = true;
  showMsg($('#auto-msg'), '');
  try {
    let data = await api('/api/exam', 'PUT', {
      title: $('#exam-title').value.trim() || '시험',
      date: 날 || null,
    });
    renderPlans(data);
    showPlanError('');

    if (!날) {
      showMsg($('#auto-msg'), data.cleared
        ? `시험일을 지웠어요. 시험까지 짜 둔 계획 ${data.cleared}개도 함께 치웠습니다`
        : '시험일을 지웠어요');
      return;
    }
    if (!계획도) {
      showMsg($('#auto-msg'), '시험일을 저장했어요');
      return;
    }
    const 몫 = shareValues();
    if (!Object.keys(몫).length) {
      showMsg($('#auto-msg'), '적어도 한 과목은 시간을 주세요');
      return;
    }
    data = await api('/api/plans/auto', 'POST', {
      minutes: pickedDayMinutes(),
      start: pickedClock(),
      repeat: $('#auto-repeat').value,
      share: 몫,
    });
    renderPlans(data);
    const 짜인것 = (data.made || [])
      .map((m) => `${m.name} ${m.minutes}분`).join(' · ');
    showMsg($('#auto-msg'),
            `시험까지 ${data.days_left}일 — ${짜인것}으로 짰어요`);
  } catch (err) {
    showMsg($('#auto-msg'), err.message);
  } finally {
    btn.disabled = false;
  }
});

/* ── 학교·학년 ─────────────────────────────────────────────
   문제는 학교급·학년마다 다르므로, 계정에 학년을 두고 문제를 만들 때
   함께 기록한다. 학년이 올라가면 여기서 바꾼다.                    */

function fillGrades(levelSel, gradeSel, keep) {
  const level = (me.levels || []).find((lv) => lv.key === levelSel.value);
  gradeSel.textContent = '';
  if (!level) {
    gradeSel.appendChild(new Option('학년', ''));
    return;
  }
  level.grades.forEach((g) => gradeSel.appendChild(new Option(`${g}학년`, g)));
  if (keep) gradeSel.value = keep;
}

$('#su-level').addEventListener('change', () =>
  fillGrades($('#su-level'), $('#su-grade')));

function renderSchoolChip() {
  const chip = $('#school-chip');
  chip.textContent = me.school || '학년 정하기';
  chip.hidden = false;
}

$('#school-chip').addEventListener('click', () => {
  const form = $('#school-form');
  form.hidden = !form.hidden;
  if (form.hidden) return;
  const levelSel = $('#me-level');
  levelSel.textContent = '';
  levelSel.appendChild(new Option('학교', ''));
  (me.levels || []).forEach((lv) => levelSel.appendChild(new Option(lv.name, lv.key)));
  levelSel.value = me.level || '';
  fillGrades(levelSel, $('#me-grade'), me.grade);
});

$('#me-level').addEventListener('change', () =>
  fillGrades($('#me-level'), $('#me-grade')));

$('#school-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  try {
    me = await api('/api/me', 'PATCH',
                   { level: $('#me-level').value, grade: $('#me-grade').value });
    renderSchoolChip();
    $('#school-form').hidden = true;
    showMsg($('#school-msg'), '');
  } catch (err) {
    showMsg($('#school-msg'), err.message);
  }
});

/* ── 계정 설정 ─────────────────────────────────────────────
   비밀번호 바꾸기와 계정 지우기. 둘 다 지금 비밀번호를 먼저 확인한다.   */

on('#go-account', 'click', () => go('account'));

function openAccount() {
  renderSwatches();
  renderDarkPick();
  const who = $('#account-who');
  who.textContent = `${me.name || me.user} · @${me.user}`;
  who.hidden = false;

  $('#pw-form').reset();
  showMsg($('#pw-msg'), '');
  // 임시 비밀번호로 들어왔으면 새 비밀번호부터 정하게 한다
  $('#pw-temp-note').hidden = !me.pw_temp;
  if (me.pw_temp) {
    $('#pw-now').value = '123456';
    $('#pw-new').focus();
  }
  $('#del-form').hidden = true;
  $('#del-open').hidden = !!me.admin ? true : false;
  $('#del-pw').value = '';
  showMsg($('#del-msg'), '');

  // 관리자 계정은 화면에서 지울 수 없다
  $('#danger-note').textContent = me.admin
    ? '관리자 계정은 여기서 지울 수 없습니다.'
    : '문제 · 오답 · 계획 · 기록이 모두 함께 지워집니다.';
  $('#del-open').hidden = !!me.admin;
  renderPinSection();
  if (me.pw_temp) {                 // 새 비밀번호를 정하기 전에는 다른 것은 막혀 있다
    $('#owner-section').hidden = true;
    return;
  }
  loadOwnerSection();
}

/* 관리자 정하기 — 서버장만 보인다. 관리자는 서버장만 정할 수 있다. */
async function loadOwnerSection() {
  $('#owner-section').hidden = !me.owner;
  if (!me.owner) return;
  showMsg($('#owner-msg'), '');
  try {
    renderOwnerList(await api('/api/owner/accounts'));
  } catch (err) {
    showMsg($('#owner-msg'), err.message);
  }
  loadMailSettings();
  loadBankSettings();
}

/* 입금 계좌 — 학생이 회원비를 보낼 서버장 계좌. 서버 PC에서만, 지금 PIN을 확인하고 바꾼다 */
async function loadBankSettings() {
  showMsg($('#bank-msg'), '');
  $('#bank-pin').value = '';
  $('#bank-fields').hidden = !me.on_server_pc;
  try {
    const { bank } = await api('/api/owner/bank');
    $('#bank-name').value = bank ? bank.bank : '';
    $('#bank-number').value = bank ? bank.number : '';
    $('#bank-holder').value = bank ? bank.holder : '';
    let note = bank
      ? `✅ 학생들에게 ${bank.bank} ${bank.number} (예금주 ${bank.holder}) 로 안내하고 있어요.`
      : '⚠️ 아직 입금 계좌를 정하지 않았어요. 정하기 전에는 학생이 결제를 신청할 수 없어요.';
    if (!me.on_server_pc) note += ' 바꾸는 것은 서버 PC에서만 할 수 있어요.';
    $('#bank-note').textContent = note;
  } catch (err) {
    showMsg($('#bank-msg'), err.message);
  }
}

on('#bank-form', 'submit', async (e) => {
  e.preventDefault();
  const btn = e.target.querySelector('button[type="submit"]');
  if (btn.disabled) return;
  btn.disabled = true;
  try {
    await api('/api/owner/bank', 'PUT', {
      bank: $('#bank-name').value.trim(),
      number: $('#bank-number').value.trim(),
      holder: $('#bank-holder').value.trim(),
      current_pin: $('#bank-pin').value.trim(),
    });
    await loadBankSettings();
    showMsg($('#bank-msg'), '입금 계좌를 저장했어요');
  } catch (err) {
    showMsg($('#bank-msg'), err.message);
  } finally {
    btn.disabled = false;
  }
});

/* 보안 알림 메일 — 서버장·관리자 계정 로그인을 폰 등에서 3번 틀리면 알린다.
   메일 비밀번호가 들어가므로 정하는 것은 서버 PC에서만. */
async function loadMailSettings() {
  showMsg($('#mail-msg'), '');
  $('#mail-pw').value = '';
  $('#mail-fields').hidden = !me.on_server_pc;
  try {
    const m = await api('/api/owner/mail');
    $('#mail-to').value = m.to;
    $('#mail-user').value = m.smtp_user;
    $('#mail-host').value = m.smtp_host;
    $('#mail-port').value = m.smtp_port;
    $('#mail-pw').placeholder = m.has_password
      ? '저장되어 있어요 (바꿀 때만 적으세요)' : 'Gmail 앱 비밀번호 16자리';
    let note = m.ready
      ? `✅ 알림이 ${m.to} 로 갑니다.`
      : '⚠️ 아직 설정하지 않았어요. 설정 전에는 알림 메일이 가지 않습니다.';
    note += ' 서버장·관리자 계정 로그인을 서버 PC가 아닌 기기에서 3번 틀리면 알려요.';
    if (!me.on_server_pc) note += ' 설정은 서버 PC에서만 바꿀 수 있어요.';
    $('#mail-note').textContent = note;
  } catch (err) {
    showMsg($('#mail-msg'), err.message);
  }
}

on('#mail-form', 'submit', async (e) => {
  e.preventDefault();
  const btn = e.target.querySelector('button[type="submit"]');
  btn.disabled = true;
  try {
    await api('/api/owner/mail', 'PUT', {
      to: $('#mail-to').value.trim(),
      smtp_user: $('#mail-user').value.trim(),
      smtp_password: $('#mail-pw').value,
      smtp_host: $('#mail-host').value.trim(),
      smtp_port: $('#mail-port').value,
    });
    await loadMailSettings();
    showMsg($('#mail-msg'), '저장했어요. 시험 메일을 보내 확인해 보세요');
  } catch (err) {
    showMsg($('#mail-msg'), err.message);
  } finally {
    btn.disabled = false;
  }
});

on('#mail-test', 'click', async () => {
  const btn = $('#mail-test');
  btn.disabled = true;
  showMsg($('#mail-msg'), '보내는 중이에요…');
  try {
    await api('/api/owner/mail/test', 'POST');
    showMsg($('#mail-msg'), '시험 메일을 보냈어요. 메일함을 확인해 보세요');
  } catch (err) {
    showMsg($('#mail-msg'), err.message);
  } finally {
    btn.disabled = false;
  }
});

function renderOwnerList(data) {
  const list = $('#owner-list');
  list.textContent = '';
  data.users.forEach((p) => {
    const li = make('li', 'owner-row');
    const who = make('div', 'owner-who');
    const name = document.createElement('strong');
    name.textContent = p.name;
    const sub = document.createElement('small');
    const tags = [`@${p.user}`];
    if (p.school) tags.push(p.school);
    if (p.owner) tags.push('서버장 (관리자 역할 포함)');
    else if (p.admin) tags.push('관리자');
    if (p.admin) {
      tags.push(!p.has_pin ? 'PIN 아직 없음'
        : p.pin_default ? 'PIN 처음 그대로(123456)' : 'PIN 바꿈');
    }
    sub.textContent = tags.join(' · ');
    who.append(name, sub);
    li.appendChild(who);

    const tools = make('div', 'owner-tools');
    // 서버장은 언제나 관리자 역할도 하므로 풀 수 없다 (config.py 에서만 바뀜)
    if (!p.owner) {
      const toggle = make('button', 'btn-sub');
      toggle.type = 'button';
      toggle.textContent = p.admin ? '관리자 풀기' : '관리자로 정하기';
      toggle.addEventListener('click', () => setAdmin(p, !p.admin));
      tools.appendChild(toggle);
    }

    // 관리자가 PIN 을 잊었을 때 처음 PIN 으로 돌린다.
    // 서버장의 PIN 은 서버 PC의 관리PIN초기화.py 로.
    if (p.admin && !p.owner && !p.pin_default) {
      const clear = make('button', 'btn-sub');
      clear.type = 'button';
      clear.textContent = 'PIN 처음으로';
      clear.addEventListener('click', () => clearPin(p));
      tools.appendChild(clear);
    }
    li.appendChild(tools);
    list.appendChild(li);
  });
}

async function setAdmin(p, on) {
  const msg = on
    ? `${p.name}(@${p.user})을(를) 관리자로 정할까요?\n\n`
      + '모든 계정을 보고 회원 기간을 바꿀 수 있게 됩니다.\n'
      + '서버 PC에서 관리 PIN을 정해야 폰에서 로그인할 수 있어요.'
    : `${p.name}(@${p.user})의 관리자를 풀까요?`;
  if (!window.confirm(msg)) return;
  try {
    renderOwnerList(await api(`/api/owner/accounts/${encodeURIComponent(p.user)}/admin`,
                              'POST', { admin: on }));
    showMsg($('#owner-msg'), on ? '관리자로 정했어요' : '관리자를 풀었어요');
    if (p.user === me.user) {        // 나 자신이면 홈의 계정 관리 버튼도 바뀐다
      me = await api('/api/me');
      me.has_users = true;
    }
  } catch (err) {
    showMsg($('#owner-msg'), err.message);
  }
}

async function clearPin(p) {
  const msg = `${p.name}(@${p.user})의 관리 PIN을 처음 PIN(123456)으로 돌릴까요?\n\n`
    + '그 뒤에는 서버 PC에서 처음 PIN으로 로그인해 새 PIN을 정해야 합니다.';
  if (!window.confirm(msg)) return;
  try {
    renderOwnerList(await api(
      `/api/owner/accounts/${encodeURIComponent(p.user)}/clear-pin`, 'POST'));
    showMsg($('#owner-msg'), 'PIN을 처음 PIN(123456)으로 돌렸어요');
  } catch (err) {
    showMsg($('#owner-msg'), err.message);
  }
}

/* 관리 PIN — 관리자·서버장만 보인다. 정하고 바꾸는 것은 서버 PC에서만. */
function renderPinSection() {
  $('#pin-section').hidden = !me.protected;
  if (!me.protected) return;
  $('#pin-form').reset();
  showMsg($('#pin-msg'), '');
  $('#pin-fields').hidden = !me.on_server_pc;
  let note;
  if (me.pin_default) {
    note = me.on_server_pc
      ? '⚠️ 지금 PIN은 처음 PIN(123456)이에요. 누구나 알 수 있는 번호라 꼭 '
        + '바꿔 주세요. 바꾸기 전에는 폰에서 이 계정으로 로그인할 수 없습니다.'
      : '⚠️ 지금 PIN은 처음 PIN(123456)이에요. 서버 PC에서 바꿔 주세요.';
  } else if (!me.has_pin) {
    note = me.on_server_pc
      ? '⚠️ 관리 PIN을 아직 정하지 않았어요. 정하기 전에는 폰 등 다른 기기에서 '
        + '이 계정으로 로그인할 수 없습니다.'
      : '관리 PIN은 서버 PC에서만 정할 수 있어요.';
  } else {
    note = me.on_server_pc
      ? '로그인할 때 비밀번호 다음에 입력하는 두 번째 비밀번호입니다. '
        + '바꾸려면 아래에 새로 정하세요.'
      : '관리 PIN이 정해져 있어요. 바꾸려면 서버 PC에서 해 주세요.';
  }
  $('#pin-note').textContent = note;
  $('#pin-form').querySelector('.btn-auth').textContent =
    me.has_pin ? 'PIN 바꾸기' : 'PIN 정하기';

  // 지금 PIN 을 확인한다. 처음 PIN(123456)은 누구나 아는 값이라 미리 채워 둔다.
  // (PIN 이 아직 없는 예전 계정만 계정 비밀번호로 확인한다)
  $('#pin-pw-label').textContent = me.has_pin ? '지금 PIN' : '비밀번호';
  $('#pin-pw').inputMode = me.has_pin ? 'numeric' : 'text';
  $('#pin-pw').maxLength = me.has_pin ? 8 : 200;
  $('#pin-pw').placeholder = me.has_pin ? '지금 쓰는 PIN' : '계정 비밀번호';
  if (me.pin_default && me.on_server_pc) $('#pin-pw').value = '123456';
}

on('#pin-form', 'submit', async (e) => {
  e.preventDefault();
  const btn = e.target.querySelector('button[type="submit"]');
  btn.disabled = true;
  try {
    const had = me.has_pin;
    const current = $('#pin-pw').value;
    me = await api('/api/pin', 'PUT', {
      current_pin: current.trim(),
      password: current,               // PIN 이 아직 없는 예전 계정만 쓴다
      pin: $('#pin-new').value.trim(),
      pin2: $('#pin-new2').value.trim(),
    });
    me.has_users = true;
    renderPinSection();
    showMsg($('#pin-msg'), had ? '관리 PIN을 바꿨어요' : '관리 PIN을 정했어요');
    renderPinWarn();
  } catch (err) {
    showMsg($('#pin-msg'), err.message);
  } finally {
    btn.disabled = false;
  }
});

on('#pw-form', 'submit', async (e) => {
  e.preventDefault();
  const btn = e.target.querySelector('button[type="submit"]');
  btn.disabled = true;
  try {
    await api('/api/password', 'POST', {
      current: $('#pw-now').value,
      new: $('#pw-new').value,
      new2: $('#pw-new2').value,
    });
    $('#pw-form').reset();
    if (me.pw_temp) {               // 임시 비밀번호를 벗어났다 → 이제 앱을 쓸 수 있다
      me = await api('/api/me');
      me.has_users = true;
      $('#pw-temp-note').hidden = true;
      go('home');
      return;
    }
    showMsg($('#pw-msg'), '비밀번호를 바꿨어요');
  } catch (err) {
    showMsg($('#pw-msg'), err.message);
  } finally {
    btn.disabled = false;
  }
});

on('#del-open', 'click', () => {
  $('#del-form').hidden = false;
  $('#del-open').hidden = true;
  $('#del-pw').focus();
});

on('#del-cancel', 'click', () => {
  $('#del-form').hidden = true;
  $('#del-open').hidden = false;
  showMsg($('#del-msg'), '');
});

on('#del-form', 'submit', async (e) => {
  e.preventDefault();
  const ask = '정말 계정을 지울까요?' + String.fromCharCode(10)
    + '문제와 기록이 모두 사라지고 되돌릴 수 없어요.';
  if (!confirm(ask)) {
    return;
  }
  try {
    const data = await api('/api/me', 'DELETE',
                           { password: $('#del-pw').value });
    signedOut(data.has_users);
    alert('계정을 지웠습니다.');
    go(data.has_users ? 'login' : 'signup');
  } catch (err) {
    showMsg($('#del-msg'), err.message);
  }
});

/* ── 앱 색 바꾸기 ───────────────────────────────────────────
   style.css 의 --brand 하나만 바꾸면 배경·버튼·글씨색이 모두 따라 바뀐다.
   고른 색은 계정에 저장해서 PC와 폰이 같은 색을 본다.              */

const DEFAULT_THEME = '#7c3aed';
const DEFAULT_DARK = 'auto';

/* 기기가 어둡게 쓰고 있는지 */
const systemDark = window.matchMedia
  ? window.matchMedia('(prefers-color-scheme: dark)') : null;

function applyTheme(color) {
  document.documentElement.style.setProperty('--brand', color || DEFAULT_THEME);
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute('content', color || DEFAULT_THEME);
}

function applyDark(mode) {
  const want = mode || DEFAULT_DARK;
  const on = want === 'on' || (want === 'auto' && systemDark && systemDark.matches);
  document.documentElement.setAttribute('data-dark', on ? 'on' : 'off');
}

// 기기 설정을 따르는 중이면, 기기가 바뀔 때 같이 바뀐다
if (systemDark && systemDark.addEventListener) {
  systemDark.addEventListener('change', () => {
    if ((me.dark || DEFAULT_DARK) === 'auto') applyDark('auto');
  });
}

async function saveDark(mode) {
  applyDark(mode);
  try {
    const data = await api('/api/dark', 'PUT', { mode });
    me.dark = data.dark;
    showMsg($('#color-msg'), '');
  } catch (err) {
    applyDark(me.dark);
    showMsg($('#color-msg'), err.message);
  }
}

function renderDarkPick() {
  const sel = $('#dark-pick');
  if (!sel) return;
  sel.textContent = '';
  (me.darks || []).forEach((d) => sel.appendChild(new Option(d.name, d.key)));
  sel.value = me.dark || DEFAULT_DARK;
}

on('#dark-pick', 'change', (e) => saveDark(e.target.value));

function renderSwatches() {
  const list = $('#swatches');
  if (!list) return;
  list.textContent = '';
  (me.themes || []).forEach((t) => {
    const li = document.createElement('li');
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'swatch' + (t.color === me.theme ? ' on' : '');
    btn.style.background = t.color;
    btn.title = t.name;
    btn.setAttribute('aria-label', t.name);
    btn.addEventListener('click', () => saveTheme(t.color));
    li.appendChild(btn);
    list.appendChild(li);
  });
  const pick = $('#color-pick');
  if (pick) pick.value = me.theme || DEFAULT_THEME;
}

async function saveTheme(color) {
  applyTheme(color);            // 누르자마자 눈에 보이게
  try {
    const data = await api('/api/theme', 'PUT', { color });
    me.theme = data.theme;
    me.themes = data.themes;
    renderSwatches();
    showMsg($('#color-msg'), '');
  } catch (err) {
    applyTheme(me.theme);       // 저장하지 못했으면 되돌린다
    showMsg($('#color-msg'), err.message);
  }
}

on('#color-pick', 'input', (e) => applyTheme(e.target.value));
on('#color-pick', 'change', (e) => saveTheme(e.target.value));
on('#color-reset', 'click', () => saveTheme(DEFAULT_THEME));

/* ── 회원 결제 ─────────────────────────────────────────────
   결제사는 아직 정하지 않았다. 지금은 주문을 남기면 관리자가 입금을 확인해
   승인하고, 결제사를 붙이면 앱을 열 때(또는 '결제 확인'을 누를 때) 서버가
   결제사에 물어보고 저절로 회원이 되거나 기간이 늘어난다.              */

on('#tier-chip', 'click', () => { if (!me.admin) go('billing'); });
on('#bill-entry', 'click', () => go('billing'));

/* 홈의 결제 카드 — 등급에 따라 다르게 보인다.
     관리자  — 카드를 아예 두지 않는다 (결제할 일이 없다)
     회원    — 기간 연장
     비회원  — 회원 결제                                        */
function renderBillEntry() {
  const card = $('#bill-entry');
  if (!card) return;

  if (me.admin) {
    card.hidden = true;
    return;
  }
  card.hidden = false;

  const icon = $('#bill-entry-icon');
  const title = $('#bill-entry-title');
  const note = $('#bill-entry-note');

  if (me.member) {
    icon.textContent = '⏳';
    title.textContent = '기간 연장';
    note.textContent = `${me.member_until} 까지 (${leftLabel(me.member_left)})`;
  } else {
    icon.textContent = '💳';
    title.textContent = '회원 결제';
    note.textContent = me.member_until
      ? '기간이 지났어요. 다시 결제하면 이어서 쓸 수 있어요'
      : '한도 없이 쓰려면 회원이 되어 주세요';
  }
}

function money(n) {
  return `${n.toLocaleString('ko-KR')}원`;
}

function renderBillNow() {
  const box = $('#bill-now');
  box.textContent = '';

  const line = make('p', 'bill-line');
  if (billing.admin) {
    line.textContent = '관리자·서버장은 언제나 회원입니다';
  } else if (billing.member) {
    line.textContent = `회원 · ${billing.member_until} 까지`
      + ` (${leftLabel(billing.member_left)})`;
  } else if (billing.expired) {
    line.textContent = `기간이 지났어요 (${billing.member_until} 까지였습니다)`;
  } else {
    line.textContent = '지금은 비회원이에요';
  }
  box.appendChild(line);

  const hint = make('p', 'bill-hint');
  hint.textContent = billing.member
    ? '기간을 더 사면 남은 기간 뒤로 이어집니다.'
    : '비회원은 과목마다 하루 5번 풀기, AI 질문 하루 10번까지 쓸 수 있어요. 문제 만들기는 제한이 없어요.';
  box.appendChild(hint);

  const el = $('#billing-state');
  // 관리자·서버장은 기간이 없어 leftLabel 이 비므로 따로 적는다
  el.textContent = billing.admin ? '관리자·서버장 (기간 없음)'
    : billing.member ? leftLabel(billing.member_left) : '비회원';
  el.hidden = false;
}

function renderPayPlans() {
  const list = $('#plan-pick');
  list.textContent = '';

  // 처음 열면 가운데(가장 많이 고르는) 것을 미리 골라 둔다
  if (!billing.plans.some((p) => p.key === pickedPlan)) {
    pickedPlan = (billing.plans[1] || billing.plans[0] || {}).key || null;
  }

  const cheapest = Math.max(...billing.plans.map((p) => p.price / p.days));

  billing.plans.forEach((plan, i) => {
    const li = document.createElement('li');
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'plan-card' + (plan.key === pickedPlan ? ' on' : '');
    btn.setAttribute('aria-pressed', String(plan.key === pickedPlan));

    const save = Math.round((1 - (plan.price / plan.days) / cheapest) * 100);
    if (save >= 5) {
      const tag = make('span', 'plan-save');
      tag.textContent = `${save}% 싸요`;
      btn.appendChild(tag);
    }

    const name = document.createElement('strong');
    name.textContent = plan.name;
    btn.appendChild(name);

    const price = make('span', 'plan-price');
    price.textContent = money(plan.price);
    btn.appendChild(price);

    const per = document.createElement('small');
    per.textContent = `한 달 ${money(Math.round(plan.price / plan.days * 30))} 꼴`;
    btn.appendChild(per);

    btn.addEventListener('click', () => {
      pickedPlan = plan.key;
      renderPayPlans();
      renderPayButton();
    });
    li.appendChild(btn);
    list.appendChild(li);
  });
}

function renderPayButton() {
  const btn = $('#bill-pay');
  const text = $('#pay-text');
  const plan = billing.plans.find((p) => p.key === pickedPlan);

  if (billing.admin) {
    text.textContent = '관리자·서버장은 결제하지 않아도 됩니다';
    btn.disabled = true;
    return;
  }
  if (!plan) {
    text.textContent = '기간을 골라 주세요';
    btn.disabled = true;
    return;
  }
  btn.disabled = false;
  text.textContent = billing.member
    ? `${money(plan.price)} 결제하고 ${plan.days}일 더 쓰기`
    : `${money(plan.price)} 결제하고 회원 되기`;
}

on('#bill-pay', 'click', () => {
  const plan = billing.plans.find((p) => p.key === pickedPlan);
  if (plan) buy(plan);
});

const ORDER_STATE = { pending: '기다리는 중', paid: '결제됨',
                      canceled: '취소됨' };

function renderOrders() {
  const list = $('#order-list');
  list.textContent = '';
  $('#order-label').hidden = !billing.orders.length;

  billing.orders.forEach((o) => {
    const li = make('li', 'card order');

    const top = make('div', 'order-top');
    const name = document.createElement('strong');
    name.textContent = `${o.name} · ${money(o.price)}`;
    top.appendChild(name);
    const state = make('span', `order-state ${o.status}`);
    state.textContent = ORDER_STATE[o.status] || o.status;
    top.appendChild(state);
    li.appendChild(top);

    const when = make('p', 'order-when');
    when.textContent = [
      o.created_at.replace('T', ' ').slice(0, 16) + ' 신청',
      o.paid_at ? o.paid_at.replace('T', ' ').slice(0, 16) + ' 결제' : null,
      o.auto ? '갱신 신청' : null,
    ].filter(Boolean).join(' · ');
    li.appendChild(when);

    if (o.status === 'pending') {
      const manual = billing.provider === 'manual';
      const code = o.code || o.id.slice(-6).toUpperCase();
      const wait = make('p', 'order-wait');
      wait.textContent = manual
        ? (billing.bank
          ? `${money(o.price)}을 위 계좌로 보내면서 입금자명에 주문번호 ${code}를 적어 주세요. `
            + '선생님이 확인하면 회원이 됩니다.'
          : '입금 계좌가 정해지면 안내해 드릴게요.')
        : '결제를 마쳤다면 아래 버튼을 눌러 주세요.';
      li.appendChild(wait);

      const row = make('div', 'account-buttons');
      if (!manual) {                 // 수동 방식에서는 눌러도 바뀌는 게 없어서 숨긴다
        const check = document.createElement('button');
        check.type = 'button';
        check.className = 'btn-sub';
        check.textContent = '결제 확인';
        check.addEventListener('click', () => checkPay(check));
        row.appendChild(check);
      }

      const off = document.createElement('button');
      off.type = 'button';
      off.className = 'btn-sub off';
      off.textContent = '그만두기';
      off.addEventListener('click', () => cancelOrder(o));
      row.appendChild(off);
      li.appendChild(row);
    }
    list.appendChild(li);
  });
}

/* 갱신 신청 안내 — 돈이 저절로 빠져나가지 않는다는 것을 분명히 알린다 */
function renderAutoNote() {
  const note = $('#auto-note');
  const skip = $('#auto-skip');

  note.textContent = billing.provider === 'manual'
    ? '켜 두면 기간이 끝나기 3일 전에 갱신 신청(주문)을 미리 만들어 드려요. '
      + '돈이 저절로 빠져나가지는 않고, 직접 입금해야 기간이 늘어나요.'
    : `켜 두면 기간이 끝나기 3일 전에 갱신 결제를 준비해요. ${billing.idle_limit}일 넘게 `
      + '앱을 쓰지 않았으면 건너뜁니다.';

  skip.textContent = billing.renew_note || '';
  skip.hidden = !billing.renew_note;
}

/* 입금 안내 — 수동 방식에서 학생에게 서버장 계좌를 보여 준다 */
function renderBank() {
  const manual = billing.provider === 'manual';
  const show = manual && !billing.admin;
  $('#bank-card').hidden = !(show && billing.bank);
  $('#bank-missing').hidden = !(show && !billing.bank);
  if (billing.bank) {
    $('#bank-line').textContent =
      `${billing.bank.bank} ${billing.bank.number} (예금주 ${billing.bank.holder})`;
  }
  // 계좌가 없으면 낼 방법이 없으니 결제 신청 버튼도 막는다
  $('#bill-pay').disabled = show && !billing.bank;
}

on('#bank-copy', 'click', async () => {
  if (!billing.bank) return;
  try {
    await navigator.clipboard.writeText(billing.bank.number);
    showMsg($('#bill-msg'), '계좌번호를 복사했어요');
  } catch (err) {
    showMsg($('#bill-msg'), `계좌번호: ${billing.bank.number}`);   // 복사가 막힌 브라우저
  }
});

function renderBilling(data) {
  billing = data;
  renderBillNow();
  renderBank();
  renderPayPlans();
  renderPayButton();
  renderAutoNote();
  renderOrders();
  $('#auto-renew').checked = !!data.auto_renew;
}

async function loadBilling() {
  try {
    renderBilling(await api('/api/billing'));
  } catch (err) {
    showMsg($('#bill-msg'), err.message);
  }
}

async function buy(plan) {
  if (!confirm(`${plan.name} · ${money(plan.price)}
신청할까요?`)) return;
  try {
    const data = await api('/api/billing/checkout', 'POST', { plan: plan.key });
    renderBilling(data);
    showMsg($('#bill-msg'), data.provider === 'manual'
      ? '신청했어요. 입금이 확인되면 회원이 됩니다.'
      : '결제를 마친 뒤 결제 확인을 눌러 주세요.');
  } catch (err) {
    showMsg($('#bill-msg'), err.message);
  }
}

async function checkPay(btn) {
  btn.disabled = true;
  try {
    const data = await api('/api/billing/check', 'POST');
    const done = (data.applied || []).length;
    renderBilling(data);
    me = await api('/api/me');
    showMsg($('#bill-msg'), done
      ? '결제가 확인됐어요. 회원이 되었습니다.'
      : '아직 결제가 확인되지 않았어요.');
  } catch (err) {
    btn.disabled = false;
    showMsg($('#bill-msg'), err.message);
  }
}

async function cancelOrder(order) {
  if (!confirm('이 신청을 그만둘까요?')) return;
  try {
    renderBilling(await api(`/api/billing/cancel/${order.id}`, 'POST'));
    showMsg($('#bill-msg'), '');
  } catch (err) {
    showMsg($('#bill-msg'), err.message);
  }
}

on('#auto-renew', 'change', async (e) => {
  try {
    renderBilling(await api('/api/billing/auto-renew', 'POST',
                            { on: e.target.checked }));
    showMsg($('#bill-msg'), e.target.checked
      ? '기간이 끝나기 3일 전에 갱신 신청을 미리 만들어 드릴게요. 입금은 직접 해 주세요.'
      : '갱신 신청을 껐어요.');
  } catch (err) {
    e.target.checked = !e.target.checked;
    showMsg($('#bill-msg'), err.message);
  }
});

/* ── 계정 관리 (관리자만) ─────────────────────────────────
   가입한 계정을 한눈에 본다. 서버도 관리자인지 다시 확인하므로
   주소창에 #admin 을 쳐 넣어도 남의 목록은 보이지 않는다.        */

on('#admin-entry', 'click', () => go('admin'));

const TIERS = [
  { key: 'owner', name: '서버장', note: '서버를 관리하고 관리자를 정합니다 (관리자 역할 포함)' },
  { key: 'admin', name: '관리자', note: '모든 한도를 무시합니다' },
  { key: 'member', name: '회원', note: '기간 안에는 한도가 없습니다' },
  { key: 'guest', name: '비회원', note: '하루 한도가 있습니다' },
];

/* 기간을 사람이 읽는 말로 — '12일 남음', '오늘까지', '3일 지남' */
function leftLabel(left) {
  if (left === null || left === undefined) return null;
  if (left > 0) return `${left}일 남음`;
  if (left === 0) return '오늘까지';
  return `${-left}일 지남`;
}

function accountRow(row) {
  const li = make('li', `account tier-${row.tier}`);

  const head = make('div', 'account-head');

  const name = document.createElement('strong');
  name.textContent = row.name || row.user;
  head.appendChild(name);

  const id = make('span', 'account-id');
  id.textContent = '@' + row.user;
  head.appendChild(id);

  const tier = make('span', `account-tag ${row.tier}`);
  tier.textContent = (TIERS.find((t) => t.key === row.tier) || {}).name || '';
  head.appendChild(tier);

  if (row.expired) {
    const gone = make('span', 'account-tag expired');
    gone.textContent = '기간 지남';
    head.appendChild(gone);
  }
  if (row.me) {
    const mine = make('span', 'account-tag');
    mine.textContent = '나';
    head.appendChild(mine);
  }
  li.appendChild(head);

  const info = make('p', 'account-info');
  info.textContent = [
    row.school,
    row.birth,
    row.created_at ? `${row.created_at.slice(0, 10)} 가입` : null,
  ].filter(Boolean).join(' · ');
  li.appendChild(info);

  if (row.last_seen) {
    const seen = make('p', 'account-info');
    seen.textContent = `마지막 사용 ${row.last_seen}`
      + (row.idle_days ? ` (${row.idle_days}일 전)` : ' (오늘)')
      + (row.auto_renew ? ' · 갱신 신청 켬' : '');
    li.appendChild(seen);
  }

  if (row.member_until) {
    const term = make('p', 'account-term' + (row.expired ? ' gone' : ''));
    term.textContent = `회원 기간 ~ ${row.member_until}`
      + ` (${leftLabel(row.member_left)})`;
    li.appendChild(term);
  }

  const stats = make('p', 'account-stats');
  [['문제', row.quiz], ['오답', row.wrong], ['계획', row.plans],
   ['질문', row.asks], ['과목', row.subjects]].forEach(([label, n]) => {
    const s = document.createElement('span');
    s.textContent = `${label} ${n}`;
    stats.appendChild(s);
  });
  li.appendChild(stats);

  // 결제를 기다리는 신청 — 입금을 확인하면 승인한다
  (row.pending || []).forEach((o) => {
    const wait = make('div', 'account-pending');

    const what = document.createElement('span');
    // 통장의 입금자명과 맞춰 볼 수 있게 주문번호를 먼저 보여 준다
    what.textContent = `결제 대기 · 주문번호 ${o.code || o.id.slice(-6).toUpperCase()} · `
      + `${o.name} ${o.price.toLocaleString('ko-KR')}원`
      + (o.auto ? ' (갱신 신청)' : '');
    wait.appendChild(what);

    const ok = document.createElement('button');
    ok.type = 'button';
    ok.className = 'btn-sub';
    ok.textContent = '입금 확인';
    ok.addEventListener('click', () => confirmPay(row, o, ok));
    wait.appendChild(ok);
    li.appendChild(wait);
  });

  // 서버장·관리자는 언제나 회원이므로 바꿀 것이 없다
  if (row.tier !== 'admin' && row.tier !== 'owner') {
    const row2 = make('div', 'account-buttons');

    const on = document.createElement('button');
    on.type = 'button';
    on.className = 'btn-sub';
    on.textContent = row.member ? '기간 연장' : '회원으로 바꾸기';
    on.addEventListener('click', () => setMember(row, true, row2));
    row2.appendChild(on);

    if (row.member || row.expired) {
      const off = document.createElement('button');
      off.type = 'button';
      off.className = 'btn-sub off';
      off.textContent = '비회원으로';
      off.addEventListener('click', () => setMember(row, false, row2));
      row2.appendChild(off);
    }

    const del = document.createElement('button');
    del.type = 'button';
    del.className = 'btn-sub del-user';
    del.textContent = '계정 지우기';
    del.addEventListener('click', () => removeAccount(row, del));
    row2.appendChild(del);

    li.appendChild(row2);
  }

  return li;
}

async function removeAccount(row, btn) {
  const ask = `${row.name}(@${row.user}) 님의 계정을 지울까요?`
    + String.fromCharCode(10)
    + '문제 · 오답 · 계획 · 기록이 모두 사라지고 되돌릴 수 없어요.';
  if (!confirm(ask)) return;
  if (prompt('확인을 위해 아이디를 그대로 적어 주세요') !== row.user) {
    showMsg($('#admin-msg'), '아이디가 달라서 지우지 않았어요');
    return;
  }
  btn.disabled = true;
  try {
    await api(`/api/admin/users/${encodeURIComponent(row.user)}`, 'DELETE');
    await loadAccounts();
    showMsg($('#admin-msg'), `${row.user} 계정을 지웠어요`);
  } catch (err) {
    btn.disabled = false;
    showMsg($('#admin-msg'), err.message);
  }
}

async function confirmPay(row, order, btn) {
  if (!confirm(`${row.name}(@${row.user}) 님의 ${order.name} `
    + `${order.price.toLocaleString('ko-KR')}원 입금을 확인했나요?
`
    + `누르면 ${order.days}일이 더해집니다.`)) return;
  btn.disabled = true;
  try {
    await api(`/api/admin/payments/${order.id}/confirm`, 'POST');
    await loadAccounts();
  } catch (err) {
    btn.disabled = false;
    showMsg($('#admin-msg'), err.message);
  }
}

async function setMember(row, turnOn, box) {
  let days = null;
  if (turnOn) {
    const asked = prompt(
      `${row.name}(@${row.user}) 님의 회원 기간을 며칠로 할까요?
`
      + (row.member
        ? `지금 만료일 ${row.member_until} 뒤로 이어집니다.`
        : '결제를 확인한 뒤에 눌러 주세요.'),
      String(memberDays));
    if (asked === null) return;          // 취소
    days = Number(asked);
    if (!Number.isInteger(days) || days < 1) {
      showMsg($('#admin-msg'), '기간은 1일 이상의 숫자로 적어 주세요');
      return;
    }
  } else if (!confirm(`${row.name}(@${row.user}) 님을 비회원으로 되돌릴까요?`)) {
    return;
  }

  box.querySelectorAll('button').forEach((b) => { b.disabled = true; });
  try {
    await api(`/api/admin/users/${encodeURIComponent(row.user)}`, 'PATCH',
              turnOn ? { member: true, days } : { member: false });
    await loadAccounts();
  } catch (err) {
    box.querySelectorAll('button').forEach((b) => { b.disabled = false; });
    showMsg($('#admin-msg'), err.message);
  }
}

function renderAccounts(data) {
  memberDays = data.member_days || memberDays;
  const list = $('#account-list');
  list.textContent = '';
  showMsg($('#admin-msg'), '');

  // 관리자 → 회원 → 비회원 순으로 구역을 나눠 담는다
  TIERS.forEach((tier) => {
    const rows = data.users.filter((u) => u.tier === tier.key);
    if (!rows.length) return;

    const head = make('li', `account-group ${tier.key}`);
    const title = document.createElement('strong');
    title.textContent = `${tier.name} ${rows.length}명`;
    head.appendChild(title);
    const note = document.createElement('small');
    note.textContent = tier.note;
    head.appendChild(note);
    list.appendChild(head);

    rows.forEach((row) => list.appendChild(accountRow(row)));
  });

  const note = $('#admin-count');
  note.textContent = `모두 ${data.count}명 · `
    + (data.owners ? `서버장 ${data.owners} · ` : '')
    + `관리자 ${data.admins} · `
    + `회원 ${data.members} · 비회원 ${data.guests}`
    + (data.expired ? ` (기간 지남 ${data.expired})` : '');
  note.hidden = false;
  $('#admin-empty').hidden = data.count > 0;
}

async function loadAccounts() {
  const empty = $('#admin-empty');
  empty.textContent = '불러오는 중이에요.';
  empty.hidden = false;
  try {
    renderAccounts(await api('/api/admin/users'));
  } catch (err) {
    $('#account-list').textContent = '';
    $('#admin-count').hidden = true;
    empty.textContent = err.message;
    empty.hidden = false;
  }
}

/* ── 과목 편집 ─────────────────────────────────────────────
   과학이 물리학·화학으로 나뉘는 것처럼 과목은 사람마다 다르다.
   이름·하루 횟수를 바꾸거나 새 과목을 추가할 수 있다.            */

function fillSubjectSelect(sel, chosen, blankLabel) {
  sel.textContent = '';
  if (blankLabel) sel.appendChild(new Option(blankLabel, ''));
  mySubjects.forEach((s) => sel.appendChild(new Option(s.name, s.id)));
  sel.value = chosen || '';
}

$('#edit-subjects').addEventListener('click', () => {
  $('#subject-edit').hidden = false;
  $('#subject-list').hidden = true;
  renderSubjectEditor();
});

$('#done-subjects').addEventListener('click', () => {
  $('#subject-edit').hidden = true;
  $('#subject-list').hidden = false;
  loadQuiz(true);
});

function renderSubjectEditor() {
  const list = $('#subject-edit-list');
  list.textContent = '';
  mySubjects.forEach((s) => {
    const li = make('li', 'subject-edit-row');
    li.style.setProperty('--accent', s.color || '#7c3aed');

    const name = document.createElement('input');
    name.type = 'text';
    name.value = s.name;
    name.maxLength = 20;
    name.setAttribute('aria-label', '과목 이름');

    const limit = document.createElement('input');
    limit.type = 'number';
    limit.min = 0;
    limit.max = 999;
    // 내가 정한 횟수(own_limit). limit 은 실제 적용 횟수라 회원은 0(무제한),
    // 비회원은 최대 5로 바뀌어 있어서, 그대로 저장하면 내 목표가 지워진다.
    const ownLimit = s.own_limit ?? s.limit;
    limit.value = ownLimit;
    limit.setAttribute('aria-label', '하루 횟수');

    const save = async () => {
      try {
        const data = await api(`/api/subjects/${s.id}`, 'PATCH',
                               { name: name.value, limit: limit.value });
        usage = data.usage;
        rememberSubjects(data.items);
        showMsg($('#subject-msg'), '');
      } catch (err) {
        showMsg($('#subject-msg'), err.message);
        name.value = s.name;
        limit.value = ownLimit;
      }
    };
    name.addEventListener('change', save);
    limit.addEventListener('change', save);

    const del = make('button', 'del');
    del.type = 'button';
    del.textContent = '×';
    del.setAttribute('aria-label', '과목 삭제');
    del.addEventListener('click', async () => {
      const ask = `'${s.name}' 과목을 지울까요?\n이 과목의 문제는 기타로 옮겨집니다.`;
      if (!window.confirm(ask)) return;
      try {
        const data = await api(`/api/subjects/${s.id}`, 'DELETE');
        usage = data.usage;
        rememberSubjects(data.items);
        renderSubjectEditor();
        showMsg($('#subject-msg'), data.moved
          ? `문제 ${data.moved}개를 '${data.moved_to}'로 옮겼어요` : '');
      } catch (err) {
        showMsg($('#subject-msg'), err.message);
      }
    });

    li.append(name, limit, del);
    list.appendChild(li);
  });
}

$('#subject-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  try {
    const data = await api('/api/subjects', 'POST',
                           { name: $('#sub-name').value,
                             limit: $('#sub-limit').value });
    usage = data.usage;
    rememberSubjects(data.items);
    $('#sub-name').value = '';
    $('#sub-limit').value = '';
    renderSubjectEditor();
    showMsg($('#subject-msg'), '');
  } catch (err) {
    showMsg($('#subject-msg'), err.message);
  }
});

/* ── 화면 크기 (폰 / PC) ───────────────────────────────────
   폰 기준으로 만들어 두면 PC에서 작아 보이므로, 넓게 보는 모드를 둔다.
   고른 값은 이 브라우저에 기억해 둔다.                            */

const VIEW_KEY = 'aistudy-view';

function currentView() {
  return localStorage.getItem(VIEW_KEY)
      || (window.innerWidth >= 900 ? 'wide' : 'phone');
}

function applyView(view) {
  document.querySelector('.phone').dataset.view = view;
  localStorage.setItem(VIEW_KEY, view);
  document.querySelectorAll('.view-btn').forEach((b) => {
    b.classList.toggle('on', b.dataset.view === view);
  });
  $('#switch-view').textContent = view === 'wide' ? '폰으로 보기' : 'PC로 보기';
}

document.querySelectorAll('.view-btn').forEach((b) => {
  b.addEventListener('click', () => applyView(b.dataset.view));
});
$('#switch-view').addEventListener('click', () => {
  applyView(currentView() === 'wide' ? 'phone' : 'wide');
});

applyView(currentView());

/* ── 오늘 날짜·시간 ─────────────────────────────────────── */

const WEEK = ['일', '월', '화', '수', '목', '금', '토'];

function tickClock() {
  const now = new Date();
  const d = $('#clock-date');
  const t = $('#clock-time');
  if (!d || !t) return;
  d.textContent = `${now.getFullYear()}년 ${now.getMonth() + 1}월 `
    + `${now.getDate()}일 (${WEEK[now.getDay()]})`;
  const h = now.getHours();
  const ampm = h < 12 ? '오전' : '오후';
  const h12 = h % 12 === 0 ? 12 : h % 12;
  t.textContent = `${ampm} ${h12}:${String(now.getMinutes()).padStart(2, '0')}`
    + `:${String(now.getSeconds()).padStart(2, '0')}`;
}

tickClock();
setInterval(tickClock, 1000);
