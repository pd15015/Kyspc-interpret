#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
v8.2 폰 원격 ON / PAUSE / OFF 리모컨 + AI v2.2 폰에서 방송 시작(원격 ON) 로직 테스트 (quickjs, Python)

 1) Code.gs — remote_state / host_ping / set_remote_state
    · 핀 오류 거절, on→pause→off→on 3단계, paused:true/false 하위 호환
    · 이미 on 이어도 set_remote_state {mode:'on'} 재전송 시 updatedAt 이 새로 올라감
    · role=host heartbeat(hostLastSeen·hostActive·hostOnline), 캐시 비움 뒤 Properties 백업 복구
    · JSONP callback, 기존 ping/poll/verify 유지, 다른 방(main) 미접촉
 2) host.html — applyRemoteState 상태 기계
    · pause/off → 즉시 halt(원격 플래그), on → 자동 재개, 수동 정지는 재개하지 않음
    · 첫 성공 폴링은 updatedAt 기준선만 기록(지난 mode:'on' 로 자동 시작 안 함)
    · 새 updatedAt 으로 올라온 ON 만 startAi(true) 자동 시작, 실패해도 재시도 폭주 없음
    · 예전 paused:true/false 응답 호환, 배지/배너 문구
 3) remote.html — 3단계 모드 매핑(MODE_INFO·modeFromState) + 방송 시작 버튼(buttonStateFor)
"""
import json
import os
import re
import sys
import time

import quickjs

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
GS_CANDIDATES = [
    os.path.join(os.path.dirname(ROOT), 'kyspc-interpret-backend', 'Code.gs'),
    os.path.join(ROOT, 'Code.gs'),
]


def find_gs():
    for p in GS_CANDIDATES:
        if os.path.exists(p):
            return p
    raise SystemExit('Code.gs not found')


passed = 0
failed = 0


def ok(name, cond, extra=''):
    global passed, failed
    if cond:
        passed += 1
        print('PASS  ' + name)
    else:
        failed += 1
        print('FAIL  ' + name + (('  ' + str(extra)) if extra else ''))


# ---------------------------------------------------------------------------
# 1) Code.gs
# ---------------------------------------------------------------------------
GS_PRELUDE = r"""
var __cache = {}, __props = {};
var PropertiesService = {
  getScriptProperties: function () { return {
    getProperty: function (k) {
      if (k === 'OPENAI_API_KEY') return '';
      if (k === 'HOST_PIN') return '15015';
      return Object.prototype.hasOwnProperty.call(__props, k) ? __props[k] : null;
    },
    setProperty: function (k, v) { __props[k] = String(v); }
  }; }
};
var CacheService = { getScriptCache: function () { return {
  get: function (k) { return Object.prototype.hasOwnProperty.call(__cache, k) ? __cache[k] : null; },
  put: function (k, v, ttl) { __cache[k] = String(v); },
  remove: function (k) { delete __cache[k]; }
}; } };
var LockService = { getScriptLock: function () { return { tryLock: function () { return true; }, releaseLock: function () {} }; } };
var ContentService = {
  createTextOutput: function (t) { return { content: t, mime: '', setMimeType: function (m) { this.mime = m; return this; } }; },
  MimeType: { JSON: 'json', JAVASCRIPT: 'javascript' }
};
var Logger = { log: function () {} };
var Utilities = { base64Decode: function () { return []; }, newBlob: function () { return {}; } };
var UrlFetchApp = { fetch: function () { return { getResponseCode: function () { return 0; }, getContentText: function () { return '{}'; } }; },
                    fetchAll: function () { return []; } };
var LanguageApp = { translate: function (t) { return t; } };
function __get(params) { var r = doGet({ parameter: params }); return JSON.stringify({ content: r.content, mime: r.mime }); }
function __post(body) { return doPost({ postData: { contents: JSON.stringify(body) } }).content; }
"""

ctx = quickjs.Context()
ctx.eval(GS_PRELUDE)
ctx.eval(open(find_gs(), encoding='utf-8').read())


def get(**params):
    out = json.loads(str(ctx.eval('__get(' + json.dumps(params) + ')')))
    return json.loads(out['content']), out


def post(body):
    return json.loads(str(ctx.eval('__post(' + json.dumps(body) + ')')))
    # __post returns a JS string directly


# 실제로는 문자열이므로 위 래핑을 단순화한 헬퍼


def post(body):
    return json.loads(str(ctx.eval('__post(' + json.dumps(body) + ')')))


ROOM = 'remotetest'

# 기본 상태
s, raw = get(api='remote_state', room=ROOM)
ok('기본 상태 on / paused=false', s.get('ok') is True and s.get('mode') == 'on' and s.get('paused') is False, s)
ok('기본 hostLastSeen 0 · hostOnline false', s.get('hostLastSeen') == 0 and s.get('hostOnline') is False, s)

# 핀 오류
r = post({'action': 'set_remote_state', 'pin': '00000', 'room': ROOM, 'mode': 'pause'})
ok('틀린 PIN 거절(bad_pin)', r.get('ok') is False and r.get('error') == 'bad_pin', r)
s, _ = get(api='remote_state', room=ROOM)
ok('거절 뒤 상태 그대로 on', s.get('mode') == 'on' and s.get('paused') is False, s)

# pause
r = post({'action': 'set_remote_state', 'pin': '15015', 'room': ROOM, 'mode': 'pause'})
ok('mode=pause → paused true', r.get('ok') is True and r.get('mode') == 'pause' and r.get('paused') is True and r.get('updatedAt', 0) > 0, r)
t_pause = r.get('updatedAt')
s, _ = get(api='remote_state', room=ROOM)
ok('GET remote_state 가 pause 를 읽음', s.get('mode') == 'pause' and s.get('paused') is True, s)

# host heartbeat
s, _ = get(api='remote_state', room=ROOM, role='host', active='1')
ok('role=host&active=1 → hostLastSeen·hostActive·hostOnline', s.get('hostLastSeen', 0) > 0 and s.get('hostActive') is True and s.get('hostOnline') is True, s)
ok('heartbeat 뒤에도 pause 유지', s.get('mode') == 'pause' and s.get('paused') is True, s)
seen1 = s.get('hostLastSeen')
s, _ = get(api='host_ping', room=ROOM, active='0')
ok('host_ping 별칭 · active=0 → hostActive false', s.get('hostActive') is False and s.get('hostLastSeen', 0) >= seen1, s)

# 캐시 비움 → Properties 백업 복구
ctx.eval('__cache = {}')
s, _ = get(api='remote_state', room=ROOM)
ok('캐시가 비워져도 Properties 백업에서 pause 복구', s.get('mode') == 'pause' and s.get('paused') is True, s)

# off
r = post({'action': 'set_remote_state', 'pin': '15015', 'room': ROOM, 'mode': 'off'})
ok('mode=off → paused true · mode off', r.get('ok') is True and r.get('mode') == 'off' and r.get('paused') is True, r)
s, _ = get(api='remote_state', room=ROOM)
ok('GET 가 off 를 읽음', s.get('mode') == 'off' and s.get('paused') is True, s)

# 하위 호환 paused:true / false
r = post({'action': 'set_remote_state', 'pin': '15015', 'room': ROOM, 'paused': True})
ok('하위 호환 paused:true → mode pause', r.get('ok') is True and r.get('mode') == 'pause' and r.get('paused') is True, r)
r = post({'action': 'set_remote_state', 'pin': '15015', 'room': ROOM, 'paused': False})
ok('하위 호환 paused:false → mode on', r.get('ok') is True and r.get('mode') == 'on' and r.get('paused') is False, r)

# on
r = post({'action': 'set_remote_state', 'pin': '15015', 'room': ROOM, 'mode': 'on'})
ok('mode=on → paused false', r.get('ok') is True and r.get('mode') == 'on' and r.get('paused') is False, r)
ok('updatedAt 갱신', r.get('updatedAt', 0) >= t_pause, r)

# 이미 on 인데 다시 mode=on (폰에서 '방송 시작') → updatedAt 이 새로 올라간다
time.sleep(0.01)
r_on2 = post({'action': 'set_remote_state', 'pin': '15015', 'room': ROOM, 'mode': 'on'})
ok('이미 on 에서 다시 mode=on → updatedAt 새로 올라감(방송 시작 신호)',
   r_on2.get('ok') is True and r_on2.get('mode') == 'on' and r_on2.get('paused') is False and
   r_on2.get('updatedAt', 0) > r.get('updatedAt', 0), r_on2)
s_on2, _ = get(api='remote_state', room=ROOM)
ok('GET remote_state 도 새 updatedAt 을 읽음', s_on2.get('updatedAt') == r_on2.get('updatedAt'), s_on2)

# 예전 paused 만 있는 상태 객체 호환
ctx.eval("__cache['remote_legacyroom'] = JSON.stringify({paused:true, updatedAt: 123, hostLastSeen: 0, hostActive: false})")
s, _ = get(api='remote_state', room='legacyroom')
ok('예전 paused-only 상태 → mode pause 로 읽음', s.get('mode') == 'pause' and s.get('paused') is True and s.get('updatedAt') == 123, s)

# JSONP
raw = json.loads(str(ctx.eval('__get(' + json.dumps({'api': 'remote_state', 'room': ROOM, 'callback': 'myCb1'}) + ')'))) 
ok('JSONP callback → myCb1({...}); · javascript', raw['content'].startswith('myCb1(') and raw['content'].endswith(');') and raw['mime'] == 'javascript', raw)

# 다른 방(main) 미접촉
s_main, _ = get(api='remote_state', room='main')
ok('main 방은 건드리지 않음(on·paused false)', s_main.get('mode') == 'on' and s_main.get('paused') is False, s_main)

# 기존 엔드포인트 유지
p, _ = get(api='ping')
ok('ping 버전 v8.2 · 기존 필드', p.get('ok') is True and 'v8.2' in p.get('version', '') and p.get('service') == 'kyspc-interpret', p)
v = post({'action': 'verify', 'pin': '15015'})
ok('verify 핀 확인 유지', v.get('ok') is True, v)
pl, _ = get(api='poll', room=ROOM, since=0)
ok('poll 엔드포인트 유지', pl.get('ok') is True and pl.get('room') == ROOM and 'lines' in pl, pl)
unk = post({'action': 'nope', 'pin': '15015'})
ok('알 수 없는 action 거절 유지', unk.get('ok') is False and unk.get('error') == 'unknown_action', unk)

# ---------------------------------------------------------------------------
# 2) host.html — applyRemoteState 상태 기계
# ---------------------------------------------------------------------------
HOST_PRELUDE = r"""
const __els = {};
function mkEl(id, tag) {
  const e = {
    id: id || '', tagName: tag || 'div', value: '', textContent: '', placeholder: '', className: '',
    dataset: {}, style: {}, disabled: false, checked: false, hidden: false,
    options: [], selectedIndex: 0, children: [], firstChild: null, lastChild: null,
    classList: { _s: new Set(), add: function (c) { this._s.add(c); }, remove: function (c) { this._s.delete(c); },
      toggle: function (c, on) { if (on === undefined) { this._s.has(c) ? this._s.delete(c) : this._s.add(c); }
                                 else if (on) this._s.add(c); else this._s.delete(c); },
      contains: function (c) { return this._s.has(c); } },
    setAttribute: function () {}, getAttribute: function () { return null; },
    addEventListener: function () {}, removeEventListener: function () {},
    appendChild: function (c) { this.children.push(c); this.firstChild = this.children[0]; this.lastChild = c; return c; },
    insertBefore: function (c) { this.children.unshift(c); this.firstChild = this.children[0]; return c; },
    removeChild: function () {}, querySelector: function () { return null; }, focus: function () {}, select: function () {},
    click: function () {}, contains: function () { return false; }
  };
  let _html = '';
  Object.defineProperty(e, 'innerHTML', { get: function () { return _html; }, set: function (v) { _html = v; e.children.length = 0; } });
  return e;
}
const document = {
  getElementById: function (id) { if (!__els[id]) __els[id] = mkEl(id); return __els[id]; },
  createElement: function (tag) { return mkEl('', tag); },
  querySelectorAll: function () { return []; },
  addEventListener: function () {}, body: { classList: mkEl().classList }, title: ''
};
const localStorage = { _d: {}, getItem: function (k) { return Object.prototype.hasOwnProperty.call(this._d, k) ? this._d[k] : null; },
  setItem: function (k, v) { this._d[k] = String(v); }, removeItem: function (k) { delete this._d[k]; } };
const location = { search: '', hostname: 'pd15015.github.io', protocol: 'https:', origin: 'https://pd15015.github.io', pathname: '/Kyspc-interpret/host.html' };
const navigator = {};
const window = { addEventListener: function () {}, AudioContext: null };
globalThis.setTimeout = function () { return 0; };
globalThis.clearTimeout = function () {};
globalThis.setInterval = function () { return 0; };
globalThis.clearInterval = function () {};
globalThis.fetch = function () { return Promise.reject(new Error('no network in test')); };
globalThis.AbortController = function () { this.signal = {}; this.abort = function () {}; };
globalThis.URLSearchParams = function (s) { this._q = {}; var m = this; String(s || '').replace(/^\?/, '').split('&').forEach(function (kv) { var i = kv.indexOf('='); if (i > 0) m._q[decodeURIComponent(kv.slice(0, i))] = decodeURIComponent(kv.slice(i + 1)); }); };
globalThis.URLSearchParams.prototype.get = function (k) { return this._q[k] === undefined ? null : this._q[k]; };
"""
host_src = open(os.path.join(ROOT, 'host.html'), encoding='utf-8').read()
host_src = re.findall(r'<script>(.*?)</script>', host_src, re.S)[-1]
hctx = quickjs.Context()
hctx.eval(HOST_PRELUDE + host_src)

# startAi / haltAi 를 기록용으로 바꿔 끼운다
hctx.eval(r"""
var __starts = 0, __halts = 0, __discards = [];
startAi = function () { __starts++; wantActive = true; };
haltAi = function (discard) { __halts++; __discards.push(!!discard); wantActive = false; };
""")

ok('초기 remoteMode on', str(hctx.eval('remoteMode')) == 'on')

hctx.eval("wantActive = true; applyRemoteState({ ok: true, mode: 'pause', paused: true });")
ok('pause → 즉시 halt(전송 버림)', int(hctx.eval('__halts')) == 1 and bool(hctx.eval('__discards[0]')) is True, hctx.eval('JSON.stringify(__discards)'))
ok('pause → wasRemotePaused true · remoteMode pause', bool(hctx.eval('wasRemotePaused')) is True and str(hctx.eval('remoteMode')) == 'pause')
ok('pause → wantActive false', bool(hctx.eval('wantActive')) is False)
ok('pause → 상태 문구 「⏸️ 폰에서 일시정지됨 (Pause)」', '폰에서 일시정지됨 (Pause)' in str(hctx.eval("document.getElementById('stateText').textContent")))
ok('pause → 배너 보임·pause 클래스·문구', bool(hctx.eval("document.getElementById('remoteBanner').hidden")) is False and
   '일시정지됨 (Pause)' in str(hctx.eval("document.getElementById('remoteBanner').textContent")) and
   bool(hctx.eval("document.getElementById('remoteBanner').classList.contains('pause')")))
ok('pause → 헤더 칩 「📱 원격 일시정지」', str(hctx.eval("document.getElementById('remoteChip').textContent")) == '📱 원격 일시정지')
ok('pause 중 다시 pause 가 와도 halt 반복 없음(이미 정지)', int(hctx.eval('__halts')) == 1 and
   int(hctx.eval("(applyRemoteState({ ok:true, mode:'pause', paused:true }), __halts)")) == 1)

hctx.eval("applyRemoteState({ ok: true, mode: 'on', paused: false });")
ok('on → 자동 재개 startAi 1회', int(hctx.eval('__starts')) == 1 and bool(hctx.eval('wantActive')) is True)
ok('on → wasRemotePaused 해제', bool(hctx.eval('wasRemotePaused')) is False)
ok('on → 배너 숨김 · 칩 「📱 원격 ON」', bool(hctx.eval("document.getElementById('remoteBanner').hidden")) is True and
   str(hctx.eval("document.getElementById('remoteChip').textContent")) == '📱 원격 ON')

# off
hctx.eval("applyRemoteState({ ok: true, mode: 'off', paused: true });")
ok('off → 즉시 halt(전송 버림) · wantActive false', int(hctx.eval('__halts')) == 2 and bool(hctx.eval('wantActive')) is False)
ok('off → 상태 문구 「⏹️ 폰에서 통역 꺼짐 (OFF)」', '폰에서 통역 꺼짐 (OFF)' in str(hctx.eval("document.getElementById('stateText').textContent")))
ok('off → 배너 문구 OFF · 칩 「📱 원격 OFF」', '통역 꺼짐 (OFF)' in str(hctx.eval("document.getElementById('remoteBanner').textContent")) and
   str(hctx.eval("document.getElementById('remoteChip').textContent")) == '📱 원격 OFF')
hctx.eval("applyRemoteState({ ok: true, mode: 'on', paused: false });")
ok('off 뒤 on → 다시 시작 startAi 2회', int(hctx.eval('__starts')) == 2 and bool(hctx.eval('wantActive')) is True)

# 예전 paused:true/false 응답 호환
hctx.eval("applyRemoteState({ ok: true, paused: true });")
ok('예전 paused:true → pause 로 처리', str(hctx.eval('remoteMode')) == 'pause' and int(hctx.eval('__halts')) == 3)
hctx.eval("applyRemoteState({ ok: true, paused: false });")
ok('예전 paused:false → on 자동 재개', int(hctx.eval('__starts')) == 3 and str(hctx.eval('remoteMode')) == 'on')

# PC에서 수동 정지한 상태(wantActive=false, wasRemotePaused=false) → remote pause 뒤 on 이 와도 멈춰 있어야 함
hctx.eval("wantActive = false; wasRemotePaused = false; applyRemoteState({ ok: true, mode: 'pause', paused: true });")
ok('수동 정지 상태에서 pause → wasRemotePaused 는 그대로 false', bool(hctx.eval('wasRemotePaused')) is False)
hctx.eval("applyRemoteState({ ok: true, mode: 'on', paused: false });")
ok('수동 정지 상태에서 on 이 와도 임의로 켜지 않음(startAi 호출 없음)', int(hctx.eval('__starts')) == 3 and bool(hctx.eval('wantActive')) is False)

# ---------------------------------------------------------------------------
# 2b) host.html — 폰에서 방송 시작(AI v2.2): 첫 폴링 기준선 · 새 updatedAt 만 자동 시작
# ---------------------------------------------------------------------------
hctx.eval(r"""
var __startsArgs = [];
startAi = function (fromRemote) { __startsArgs.push(!!fromRemote); __starts++; wantActive = true; };
wantActive = false; wasRemotePaused = false; lastRemoteUpdatedAt = null; __starts = 0; __startsArgs = [];
""")

hctx.eval("applyRemoteState({ ok: true, mode: 'on', paused: false, updatedAt: 5000, hostActive: false });")
ok('첫 폴링: 지난 mode:on 으로는 자동 시작 안 함', int(hctx.eval('__starts')) == 0 and bool(hctx.eval('wantActive')) is False)
ok('첫 폴링: lastRemoteUpdatedAt=5000 기준선 기록', int(hctx.eval('lastRemoteUpdatedAt')) == 5000)
hctx.eval("applyRemoteState({ ok: true, mode: 'on', paused: false, updatedAt: 5000, hostActive: false });")
ok('같은 updatedAt 재폴링 → 시작 안 함', int(hctx.eval('__starts')) == 0 and bool(hctx.eval('wantActive')) is False)

hctx.eval("applyRemoteState({ ok: true, mode: 'on', paused: false, updatedAt: 8000, hostActive: false });")
ok('새 updatedAt + mode on → startAi(true) 자동 시작', int(hctx.eval('__starts')) == 1 and
   bool(hctx.eval('__startsArgs[0]')) is True and bool(hctx.eval('wantActive')) is True)
ok('lastRemoteUpdatedAt 8000 으로 갱신', int(hctx.eval('lastRemoteUpdatedAt')) == 8000)
hctx.eval("applyRemoteState({ ok: true, mode: 'on', paused: false, updatedAt: 8000, hostActive: false });")
ok('자동 시작 뒤 같은 updatedAt 폴링 → 중복 시작 없음', int(hctx.eval('__starts')) == 1)

hctx.eval("applyRemoteState({ ok: true, mode: 'pause', paused: true, updatedAt: 9000 });")
ok('pause → halt · wasRemotePaused · lastRemoteUpdatedAt 9000', bool(hctx.eval('wantActive')) is False and
   bool(hctx.eval('wasRemotePaused')) is True and int(hctx.eval('lastRemoteUpdatedAt')) == 9000)
hctx.eval("applyRemoteState({ ok: true, mode: 'on', paused: false, updatedAt: 10000 });")
ok('pause 뒤 새 updatedAt 의 on → 재개(startAi 2회)', int(hctx.eval('__starts')) == 2 and bool(hctx.eval('wantActive')) is True)

# 마이크 권한 거부 등으로 startAi 가 실패(wantActive 가 안 켜짐)해도 같은 updatedAt 으로 재시도하지 않는다
hctx.eval(r"""
startAi = function (fromRemote) { __starts++; __startsArgs.push(!!fromRemote); };   // 실패: wantActive 를 켜지 않음
wantActive = false; wasRemotePaused = false; __starts = 0; __startsArgs = [];
applyRemoteState({ ok: true, mode: 'on', paused: false, updatedAt: 20000, hostActive: false });
""")
ok('실패해도 새 updatedAt 에 한 번만 시도', int(hctx.eval('__starts')) == 1 and bool(hctx.eval('wantActive')) is False)
hctx.eval("applyRemoteState({ ok: true, mode: 'on', paused: false, updatedAt: 20000, hostActive: false }); applyRemoteState({ ok: true, mode: 'on', paused: false, updatedAt: 20000, hostActive: false }); applyRemoteState({ ok: true, mode: 'on', paused: false, updatedAt: 20000, hostActive: false });")
ok('실패 뒤 폴링 3번 더 와도 재시도 폭주 없음', int(hctx.eval('__starts')) == 1)
hctx.eval("applyRemoteState({ ok: true, mode: 'on', paused: false, updatedAt: 30000, hostActive: false });")
ok('실패 뒤 폰에서 ON 재시도(updatedAt 새 값) → 한 번 더 시도', int(hctx.eval('__starts')) == 2)

# 첫 폴링이 pause 이고 이미 듣고 있던 경우는 그대로 일시정지
hctx.eval("wantActive = true; wasRemotePaused = false; lastRemoteUpdatedAt = null; applyRemoteState({ ok: true, mode: 'pause', paused: true, updatedAt: 40000 });")
ok('첫 폴링 pause + 듣는 중 → 즉시 halt · 기준선 40000', bool(hctx.eval('wantActive')) is False and
   bool(hctx.eval('wasRemotePaused')) is True and int(hctx.eval('lastRemoteUpdatedAt')) == 40000)

# ---------------------------------------------------------------------------
# 3) remote.html — 3단계 모드 매핑
# ---------------------------------------------------------------------------
REMOTE_PRELUDE = r"""
const __rels = {};
function mkEl2(id) {
  return { id: id || '', value: '', textContent: '', className: '', hidden: false, disabled: false, href: '', style: {}, dataset: {},
    classList: { _s: new Set(), add: function (c) { this._s.add(c); }, remove: function (c) { this._s.delete(c); },
      toggle: function (c, on) { if (on) this._s.add(c); else this._s.delete(c); }, contains: function (c) { return this._s.has(c); } },
    setAttribute: function () {}, addEventListener: function () {}, querySelector: function () { return mkEl2('q'); }, focus: function () {}, select: function () {} };
}
const document = {
  getElementById: function (id) { if (!__rels[id]) __rels[id] = mkEl2(id); return __rels[id]; },
  querySelectorAll: function () { return []; }, addEventListener: function () {}, createElement: function () { return mkEl2('s'); },
  head: { appendChild: function () {} }, hidden: false
};
const window = {};
const localStorage = { _d: {}, getItem: function (k) { return this._d[k] || null; }, setItem: function (k, v) { this._d[k] = String(v); } };
const location = { search: '', origin: 'https://pd15015.github.io', pathname: '/Kyspc-interpret/remote.html' };
globalThis.setTimeout = function () { return 0; };
globalThis.clearTimeout = function () {};
globalThis.setInterval = function () { return 0; };
globalThis.clearInterval = function () {};
globalThis.URLSearchParams = function (s) { this._q = {}; var m = this; String(s || '').replace(/^\?/, '').split('&').forEach(function (kv) { var i = kv.indexOf('='); if (i > 0) m._q[decodeURIComponent(kv.slice(0, i))] = decodeURIComponent(kv.slice(i + 1)); }); };
globalThis.URLSearchParams.prototype.get = function (k) { return this._q[k] === undefined ? null : this._q[k]; };
"""
rem_src = open(os.path.join(ROOT, 'remote.html'), encoding='utf-8').read()
rem_js = re.findall(r'<script>(.*?)</script>', rem_src, re.S)[-1]
rctx = quickjs.Context()
rctx.eval(REMOTE_PRELUDE + rem_js)

ok('remote MODE_INFO 3단계', sorted(json.loads(str(rctx.eval('JSON.stringify(Object.keys(MODE_INFO))')))) == ['off', 'on', 'pause'])
ok('remote modeFromState pause/off/on', str(rctx.eval("modeFromState({mode:'pause'})")) == 'pause' and
   str(rctx.eval("modeFromState({mode:'off'})")) == 'off' and str(rctx.eval("modeFromState({mode:'on'})")) == 'on')
ok('remote 예전 paused:true → pause · false → on', str(rctx.eval('modeFromState({paused:true})')) == 'pause' and
   str(rctx.eval('modeFromState({paused:false})')) == 'on')
ok('remote 기본 방 main', str(rctx.eval('ROOM')) == 'main')
ok('remote POLL_MS 3000 · HOST_STALE_MS 12000', int(rctx.eval('POLL_MS')) == 3000 and int(rctx.eval('HOST_STALE_MS')) == 12000)
ok('remote 3단계 상태 문구', '통역 켜짐 (ON)' in str(rctx.eval('MODE_INFO.on.title')) and
   '일시정지 (Pause)' in str(rctx.eval('MODE_INFO.pause.title')) and '통역 꺼짐 (OFF)' in str(rctx.eval('MODE_INFO.off.title')))

# --- remote.html 방송 시작 버튼(buttonStateFor): mode 가 이미 on 이어도 방송실 PC가 대기 중이면 ON 을 연다 ---
def bs(expr):
    return json.loads(str(rctx.eval('JSON.stringify(' + expr + ')')))

rctx.eval('startPendingUntil = 0;')
b = bs("buttonStateFor('on', 'on', false)")
ok('ON 버튼: mode on + hostActive false → 열림 · 방송 시작',
   b.get('disabled') is False and b.get('label') == '방송 시작' and b.get('startable') is True and b.get('pressed') is False, b)
b = bs("buttonStateFor('on', 'on', true)")
ok('ON 버튼: mode on + hostActive true → 비활성 · 지금 상태',
   b.get('disabled') is True and b.get('label') == '지금 상태' and b.get('pressed') is True and b.get('startable') is False, b)
b = bs("buttonStateFor('on', 'pause', true)")
ok('ON 버튼: mode pause → 열림 · 누르기', b.get('disabled') is False and b.get('label') == '누르기', b)
b = bs("buttonStateFor('on', 'off', false)")
ok('ON 버튼: mode off → 열림 · 누르기', b.get('disabled') is False and b.get('label') == '누르기', b)
b = bs("buttonStateFor('pause', 'pause', false)")
ok('Pause 버튼: 현재 상태 → 비활성 · 지금 상태', b.get('disabled') is True and b.get('label') == '지금 상태', b)
b = bs("buttonStateFor('off', 'off', false)")
ok('OFF 버튼: 현재 상태 → 비활성 · 지금 상태', b.get('disabled') is True and b.get('label') == '지금 상태', b)
rctx.eval('startPendingUntil = Date.now() + 5000;')
b = bs("buttonStateFor('on', 'on', false)")
ok('방송 시작 직후 → 시작 중… 으로 잠금', b.get('disabled') is True and b.get('pending') is True and b.get('label') == '시작 중…', b)
rctx.eval('startPendingUntil = 0;')

# applyState: ON + 방송실 PC 대기 중 → 상태 설명이 '방송 시작(ON)' 을 안내, 첫 폴링 뒤 버튼 라벨도 방송 시작
rctx.eval("applyState({ ok: true, mode: 'on', paused: false, hostActive: false, hostLastSeen: 1000, serverTimeMs: 2000, hostOnline: true, updatedAt: 5000, room: 'remotetest' });")
desc_wait = str(rctx.eval("document.getElementById('stateDesc').textContent"))
ok('remote 상태 설명: ON + PC 대기 중 → 방송 시작(ON) 안내', '방송 시작(ON)' in desc_wait and '대기 중' in desc_wait, desc_wait)
rctx.eval("applyState({ ok: true, mode: 'on', paused: false, hostActive: true, hostLastSeen: 1000, serverTimeMs: 2000, hostOnline: true, updatedAt: 5000, room: 'remotetest' });")
desc_live = str(rctx.eval("document.getElementById('stateDesc').textContent"))
ok('remote 상태 설명: 듣는 중이면 기본 문구', desc_live == str(rctx.eval('MODE_INFO.on.desc')), desc_live)
ok('remote 방송실 PC 상태 문구: 듣는 중', str(rctx.eval("document.getElementById('pcSub').textContent")) == '지금 듣는 중')
rctx.eval("applyState({ ok: true, mode: 'on', paused: false, hostActive: false, hostLastSeen: 1000, serverTimeMs: 2000, hostOnline: false, updatedAt: 5000, room: 'remotetest' });")
desc_off = str(rctx.eval("document.getElementById('stateDesc').textContent"))
ok('remote 상태 설명: PC가 열려 있지 않으면 host.html 안내', '방송실 PC가 아직 열려 있지 않습니다' in desc_off, desc_off)

print('\nTOTAL: %d PASS, %d FAIL' % (passed, failed))
sys.exit(0 if failed == 0 else 1)
