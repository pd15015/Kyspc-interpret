#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
host-v55.html / host.html(host-ai.html) / index.html 의 스크립트를 그대로 불러와(브라우저 없이 quickjs 위에서)
핵심 로직을 검증한다: 방향 설정, 인식 언어, 끊어 읽기 5단계 기준, 전송 페이로드,
자막 언어 판정, TTS 언어·속도(0.7x~1.6x).
"""
import re, sys, pathlib, json
import quickjs

ROOT = pathlib.Path(__file__).resolve().parent.parent

def script_of(path, marker):
    html = pathlib.Path(path).read_text(encoding='utf-8')
    blocks = re.findall(r'<script>(.*?)</script>', html, re.S)
    for b in blocks:
        if marker in b:
            return b
    raise SystemExit('script with marker not found: ' + marker)

PRELUDE = r"""
// ---- 최소 DOM/브라우저 스텁 ----
const __els = {};
function mkEl(id, tag) {
  const e = {
    id: id || '', tagName: tag || 'div',
    value: '', textContent: '', placeholder: '', className: '',
    dataset: {}, style: {}, disabled: false, checked: false,
    options: [], selectedIndex: 0, children: [], firstChild: null, lastChild: null,
    classList: {
      _s: new Set(),
      add(c){ this._s.add(c); }, remove(c){ this._s.delete(c); },
      toggle(c, on){ if (on === undefined) { this._s.has(c) ? this._s.delete(c) : this._s.add(c); }
                     else if (on) this._s.add(c); else this._s.delete(c); },
      contains(c){ return this._s.has(c); }
    },
    setAttribute(){}, getAttribute(){ return null; },
    addEventListener(){}, removeEventListener(){},
    appendChild(c){ this.children.push(c); this.firstChild = this.children[0]; this.lastChild = c; return c; },
    insertBefore(c){ this.children.unshift(c); this.firstChild = this.children[0];
                     this.lastChild = this.children[this.children.length-1]; return c; },
    removeChild(c){ const i = this.children.indexOf(c); if (i >= 0) this.children.splice(i,1);
                    this.firstChild = this.children[0] || null;
                    this.lastChild = this.children[this.children.length-1] || null; },
    querySelector(){ return null; }, focus(){}, select(){}, click(){}, contains(){ return false; }
  };
  // innerHTML = '' 는 실제 DOM 처럼 자식을 비운다
  let _html = '';
  Object.defineProperty(e, 'innerHTML', {
    get(){ return _html; },
    set(v){ _html = v; e.children.length = 0; e.firstChild = null; e.lastChild = null; }
  });
  return e;
}
const document = {
  _l: __els,
  getElementById(id){ if (!__els[id]) __els[id] = mkEl(id); return __els[id]; },
  createElement(tag){ return mkEl('', tag); },
  querySelectorAll(){ return globalThis.__modeBtns || []; },
  addEventListener(){}, body: { classList: mkEl().classList }, title: ''
};
const localStorage = {
  _d: {},
  getItem(k){ return Object.prototype.hasOwnProperty.call(this._d, k) ? this._d[k] : null; },
  setItem(k, v){ this._d[k] = String(v); },
  removeItem(k){ delete this._d[k]; }
};
if (typeof URLSearchParams === 'undefined') {
  globalThis.URLSearchParams = function (s) {
    this._q = {};
    String(s || '').replace(/^\?/, '').split('&').forEach((kv) => {
      const i = kv.indexOf('=');
      if (i > 0) this._q[decodeURIComponent(kv.slice(0, i))] = decodeURIComponent(kv.slice(i + 1));
    });
  };
  URLSearchParams.prototype.get = function (k) { return this._q[k] === undefined ? null : this._q[k]; };
}
if (typeof setTimeout === 'undefined') { globalThis.setTimeout = function(){ return 0; }; }
if (typeof clearTimeout === 'undefined') { globalThis.clearTimeout = function(){}; }
if (typeof setInterval === 'undefined') { globalThis.setInterval = function(){ return 0; }; }
if (typeof clearInterval === 'undefined') { globalThis.clearInterval = function(){}; }
const __sent = [];   // enqueue 로 나간 요청
const __speech = []; // speak() 로 나간 발화
const location = { search: '', hostname: 'pd15015.github.io', protocol: 'https:',
                   origin: 'https://pd15015.github.io', pathname: '/Kyspc-interpret/host.html' };
const navigator = {};
"""

def run_host():
    src = script_of(ROOT / 'host-v55.html', 'KYSPC 실시간 통역 · 방송실 화면 (host)')
    hostpre = r"""
    // 가짜 음성 인식: lang 만 기록하고 시작/정지된다
    function FakeSR(){ this.lang=''; this.continuous=false; this.interimResults=false;
      this.maxAlternatives=1; this.startCount=0; this.stopCount=0; this._ends=[]; }
    FakeSR.prototype.start = function(){ this.startCount++; if (this.onstart) this.onstart(); };
    FakeSR.prototype.stop  = function(){ this.stopCount++; if (this.onend) this.onend(); };
    FakeSR.prototype.abort = function(){ this.stopCount++; if (this.onend) this.onend(); };
    FakeSR.prototype.emit = function(results){ if (this.onresult) this.onresult({ resultIndex: 0, results: results }); };
    const window = { SpeechRecognition: FakeSR, addEventListener(){}, };
    globalThis.__mkResults = function(items){   // [{text, final}]
      const arr = items.map(function(it){
        const alt = [{ transcript: it.text }];
        alt.isFinal = !!it.final;
        return alt;
      });
      arr.length = items.length;
      return arr;
    };
    """
    test = r"""
    const __out = [];
    function ok(name, cond, extra){ __out.push((cond ? 'PASS' : 'FAIL') + '  ' + name + (extra ? '  ' + extra : '')); }
    function eq(name, a, b){ ok(name, JSON.stringify(a) === JSON.stringify(b), 'got=' + JSON.stringify(a) + ' want=' + JSON.stringify(b)); }

    // --- 1. 기본 모드 = 한→영 ---
    eq('기본 방향 src', MODE().src, 'ko'); eq('기본 방향 tgt', MODE().tgt, 'en');
    eq('기본 인식 언어', MODE().rec, 'ko-KR');
    eq('기본 속도 기준(빠름 20자)', speedCfg().maxChars, 20);

    // --- 2. 모드 전환: 영→한 ---
    setMode('en2ko');
    eq('전환 후 src', MODE().src, 'en'); eq('전환 후 tgt', MODE().tgt, 'ko');
    eq('전환 후 인식 언어', MODE().rec, 'en-US');
    eq('전환 후 저장', localStorage.getItem('kh_mode'), 'en2ko');
    eq('전환 후 빠름 기준(40자)', speedCfg().maxChars, 40);
    eq('전환 후 보통 기준(65자)', (SPEEDS.en.normal.maxChars), 65);
    eq('수동 입력 안내문', document.getElementById('manualIn').placeholder, '영어 직접 입력 (announcements, prayer, etc.)');
    eq('버튼 on 표시(영→한)', __modeBtns[1].classList.contains('on'), true);
    eq('버튼 on 해제(한→영)', __modeBtns[0].classList.contains('on'), false);

    // --- 3. 영어 끊기: 단어 중간에서 자르지 않는다 ---
    eq('영어 구두점 경계만', boundaryCuts('Brothers and sisters, let us pray'), [21]);
    eq('영어 어미 규칙 미적용(다/요)', boundaryCuts('Hana and dula'), []);
    eq('한국어 어미 규칙 유지', (function(){ setMode('ko2en'); const r = boundaryCuts('하나님이 세상을 사랑하시다 이렇게'); setMode('en2ko'); return r.length > 0; })(), true);

    // --- 4. 영어 길이 끊기(빠름 40자) ---
    (function(){
      function setPend(txt){ resetStream(); rstate.words = norm(txt).split(' '); rstate.sentCount = 0; rstate.changedAt = Date.now(); }
      const sText = 'For God so loved the world that he gave his one and only Son, so that everyone who believes';
      setPend(sText);
      const before = __sent.length;
      flushByLength();
      ok('40자 넘으면 끊어 보낸다', __sent.length === before + 1, 'sent=' + JSON.stringify(__sent.slice(before)));
      const chunk = __sent.length > before ? __sent[__sent.length-1].text : '';
      ok('보낸 조각이 자연 경계, hardChars 이내', chunk.length >= 20 && chunk.length <= SPEEDS.en.fast.hardChars, 'len=' + chunk.length + ' chunk=' + chunk);
      const c2 = SPEEDS.en.fast;
      setPend('we are gathered here today to worship our gracious and loving heavenly father together');
      flushByLength();
      const ch2 = __sent[__sent.length-1].text;
      ok('구두점이 없으면 어절 경계로 끊되 hardChars 이내',
         ch2.length <= c2.hardChars && ch2.indexOf(' ') > 0, 'len=' + ch2.length + ' chunk=' + ch2);
      ok('단어 중간에서 자르지 않음(마지막이 온전한 단어)',
         /[A-Za-z',.]$/.test(chunk) && chunk.slice(-1) !== ' ' , 'tail=' + JSON.stringify(chunk.slice(-12)));
      ok('보낸 조각이 원문의 앞부분과 일치', sText.indexOf(chunk) === 0, 'chunk=' + chunk);
    })();

    // --- 5. 짧은 영어는 아직 보내지 않는다 ---
    (function(){
      resetStream(); rstate.words = norm('Let us pray').split(' '); rstate.sentCount = 0; rstate.changedAt = Date.now();
      const before = __sent.length;
      flushByLength();
      ok('짧은 영어 interim 은 기다린다', __sent.length === before);
      resetStream();
    })();

    // --- 6. 수동 입력·음성 조각의 전송 페이로드가 방향을 싣는다 ---
    (function(){
      const before = __sent.length;
      sendChunk('Good morning, everyone.');
      const p = __sent[__sent.length-1];
      eq('수동/음성 전송 src', p.src, 'en'); eq('전송 tgt', p.tgt, 'ko');
      eq('전송 action', p.action, 'translate');
      eq('전송 text', p.text, 'Good morning, everyone.');
    })();

    // --- 7. 음성 인식 언어가 모드에 따라 바뀐다 ---
    (function(){
      rec = buildRecognition();
      eq('영→한 인식 객체 lang', rec.lang, 'en-US');
      // 듣는 중에 모드를 바꾸면 같은 객체의 lang 이 바뀐다
      wantActive = true;
      setMode('ko2en');
      eq('듣는 중 전환 후 lang', rec.lang, 'ko-KR');
      ok('듣는 중이면 재시작 요청', rec.stopCount > 0, 'stopCount=' + rec.stopCount);
      wantActive = false;
    })();

    // --- 7-1. 워치독: onresult 가 오래 없으면 끊고 재시작 ---
    (function(){
      rec = buildRecognition();
      wantActive = true; starting = false;
      rec.onstart();                    // lastResultAt / recStartedAt 설정
      const t0 = lastResultAt;
      ok('워치독: 방금 결과가 있으면 재시작 안 함', watchdogCheck(t0 + 5000) === false);
      const before = rec.stopCount;
      ok('워치독: 20초 넘게 결과 없으면 재시작', watchdogCheck(t0 + WATCHDOG_SILENCE_MS + 1000) === true);
      ok('워치독: 인식기 중단 호출', rec.stopCount > before, 'stopCount=' + rec.stopCount);
      ok('워치독: 최대 세션 나이 5분', WATCHDOG_MAX_SESSION_MS === 300000);
      wantActive = false; rec = null;
    })();

    // --- 8. 기록: 방향에 맞는 원문/번역 표시 ---
    (function(){
      logBox.children.length = 0; logBox.firstChild = null;
      addLogResult({ src: 'en', tgt: 'ko', text: 'God is love.', ko: '하나님은 사랑이시다.', en: 'God is love.' },
                   { ok: true, src: 'en', tgt: 'ko', ko: '하나님은 사랑이시다.', en: 'God is love.' });
      const item = logBox.children[0];
      eq('기록 원문', item.children[0].textContent, '🇺🇸 God is love.');
      eq('기록 번역', item.children[1].textContent, '🇰🇷 하나님은 사랑이시다.');
    })();

    // --- 9. 한→영 로그는 한국어 원문 / 영어 번역 ---
    (function(){
      logBox.children.length = 0; logBox.firstChild = null;
      addLogResult({ src: 'ko', tgt: 'en', text: '평안을 빕니다' },
                   { ok: true, src: 'ko', tgt: 'en', ko: '평안을 빕니다', en: 'Peace be with you.' });
      const item = logBox.children[0];
      eq('한→영 원문', item.children[0].textContent, '🇰🇷 평안을 빕니다');
      eq('한→영 번역', item.children[1].textContent, '🇺🇸 Peace be with you.');
    })();

    // --- 10. 모드 저장값 복원 ---
    ok('모드 저장/복원 키', localStorage.getItem('kh_mode') === 'ko2en');

    // --- 11. 끊어 읽기 5단계 표 (초고속·빠름·보통·여유·문장 끝) ---
    eq('속도 단계 목록', SPEED_KEYS, ['turbo', 'fast', 'normal', 'slow', 'final']);
    eq('기본 끊어 읽기 단계', speedKey, 'fast');
    eq('예전 저장값 fast 그대로', resolveSpeedKey('fast'), 'fast');
    eq('예전 저장값 normal 그대로', resolveSpeedKey('normal'), 'normal');
    eq('예전 저장값 final 그대로', resolveSpeedKey('final'), 'final');
    eq('모르는 저장값은 빠름', resolveSpeedKey('turbo2'), 'fast');
    eq('한국어 초고속', [SPEEDS.ko.turbo.pause, SPEEDS.ko.turbo.maxChars, SPEEDS.ko.turbo.hardChars], [300, 12, 20]);
    eq('한국어 빠름', [SPEEDS.ko.fast.pause, SPEEDS.ko.fast.maxChars, SPEEDS.ko.fast.hardChars], [500, 20, 30]);
    eq('한국어 보통', [SPEEDS.ko.normal.pause, SPEEDS.ko.normal.maxChars, SPEEDS.ko.normal.hardChars], [1100, 32, 46]);
    eq('한국어 여유', [SPEEDS.ko.slow.pause, SPEEDS.ko.slow.maxChars, SPEEDS.ko.slow.hardChars], [1600, 45, 64]);
    eq('영어 초고속', [SPEEDS.en.turbo.pause, SPEEDS.en.turbo.maxChars, SPEEDS.en.turbo.hardChars], [300, 24, 36]);
    eq('영어 빠름', [SPEEDS.en.fast.pause, SPEEDS.en.fast.maxChars, SPEEDS.en.fast.hardChars], [500, 40, 55]);
    eq('영어 보통', [SPEEDS.en.normal.pause, SPEEDS.en.normal.maxChars, SPEEDS.en.normal.hardChars], [1100, 65, 90]);
    eq('영어 여유', [SPEEDS.en.slow.pause, SPEEDS.en.slow.maxChars, SPEEDS.en.slow.hardChars], [1600, 90, 120]);
    eq('문장 끝은 길이 끊기 없음', [SPEEDS.ko.final.maxChars, SPEEDS.en.final.maxChars, SPEEDS.ko.final.pause], [0, 0, 0]);
    eq('번역 요청 타임아웃 8초', TRANSLATE_TIMEOUT_MS, 8000);
    eq('대기열 글자 상한(비상용)', QUEUE_MAX_CHARS, 6000);
    ok('확정 토막 최소 길이 설정 있음', MIN_FINAL_CHARS >= 1 && FINAL_GRACE_MS > 0);
    eq('v5.4 확정 토막 유예 550ms', FINAL_GRACE_MS, 550);
    eq('v5.4 짧은 조각 보류 유예 550ms', HELD_GRACE_MS, 550);
    eq('v5.4 배치 최대 4문장', BATCH_MAX_ITEMS, 4);
    ok('v5.4 배치 타임아웃 설정', BATCH_TIMEOUT_MS >= 8000);

    // --- 12. 단계를 고르면 선택값·배지·안내가 함께 바뀐다 ---
    (function(){
      speedKey = 'normal'; applySpeedUi();
      eq('보통 선택 시 select 값', speedSel.value, 'normal');
      eq('보통 배지', speedChip.textContent, '보통');
      ok('보통 안내 1.1초', speedHint.textContent.indexOf('1.1초') >= 0, 'hint=' + speedHint.textContent);
      speedKey = 'turbo'; applySpeedUi();
      ok('초고속 안내 0.3초', speedHint.textContent.indexOf('0.3초') >= 0, 'hint=' + speedHint.textContent);
      eq('초고속 배지', speedChip.textContent, '초고속');
      speedKey = 'slow'; applySpeedUi();
      ok('여유 안내 1.6초', speedHint.textContent.indexOf('1.6초') >= 0, 'hint=' + speedHint.textContent);
      speedKey = 'final'; applySpeedUi();
      eq('문장 끝 배지', speedChip.textContent, '문장 끝');
      ok('문장 끝 안내', speedHint.textContent.indexOf('문장이 완전히 끝날 때까지') >= 0, 'hint=' + speedHint.textContent);
    })();

    // --- 13. 쉼(무음) 기준: 단계마다 0.3 / 0.5 / 1.1 / 1.6초 ---
    (function(){
      setMode('ko2en');
      wantActive = true;
      function pauseCase(key, agoMs, text, wantSend, name){
        speedKey = key; applySpeedUi();
        resetStream();
        rstate.words = norm(text).split(' ');
        rstate.sentCount = 0;
        rstate.changedAt = Date.now() - agoMs;
        const before = __sent.length;
        flushOnPause();
        ok(name, (__sent.length === before + 1) === wantSend,
           'sent=' + JSON.stringify(__sent.slice(before).map(function(p){ return p.text; })));
        resetStream();
      }
      pauseCase('turbo', 350,  '오늘은 주일입니다 여러분', true,  '초고속: 0.35초 쉼이면 보낸다');
      pauseCase('fast',  350,  '오늘은 주일이에요 여러분', false, '빠름: 0.35초로는 아직 기다린다');
      pauseCase('fast',  550,  '성도 여러분 환영합니다',     true,  '빠름: 0.55초면 보낸다');
      pauseCase('normal', 750,  '주님께 감사드립니다',       false, '보통: 0.75초로는 기다린다');
      pauseCase('normal', 1150, '평안을 빕니다 여러분',      true,  '보통: 1.15초면 보낸다');
      pauseCase('slow',  1150, '말씀을 함께 읽겠습니다',     false, '여유: 1.15초로는 기다린다');
      pauseCase('slow',  1700, '은혜의 자리에 오신 것을',    true,  '여유: 1.7초면 보낸다');
      pauseCase('final', 5000, '문장이 끝날 때까지 기다립니다', false, '문장 끝: 짧게 멈춰도 보내지 않는다');
      resetStream();
      speedKey = 'fast'; applySpeedUi();
    })();

    // --- 13b. v5.4 대기 시간 단축: 짧은 조각도 550ms 만 기다리고, 보류 확정 뒤엔 바로 보낸다 ---
    (function(){
      setMode('ko2en');
      wantActive = true;
      // (1) 빠름: 확정된 짧은 조각 '있느' — acceptFinal 이 finalPending 을 세운 상태.
      //     예전에는 max(pause,1500)=1500ms + pause 500ms 로 2초까지 걸렸다.
      speedKey = 'fast'; applySpeedUi();
      resetStream();
      rstate.changedAt = Date.now() - 600;
      heldWords = ['있느'];
      rstate.finalPending = true;
      let before = __sent.length;
      flushOnPause();
      ok('빠름: 확정 토막이 600ms 에 보낸다(예전 1300~2000ms)', __sent.length === before + 1 && __sent[__sent.length-1].text === '있느',
         JSON.stringify(__sent.slice(before).map(function(p){ return p.text; })));
      resetStream();
      rstate.changedAt = Date.now() - 400;
      heldWords = ['있느'];
      rstate.finalPending = true;
      before = __sent.length;
      flushOnPause();
      ok('빠름: 확정 토막도 400ms 에서는 아직 기다린다', __sent.length === before);
      resetStream();
      // (1b) 빠름: 보류된 조각이 finalPending 이 아니면 아직 보내지 않는다(단어 중간 조각 방지 유지)
      rstate.changedAt = Date.now() - 600;
      heldWords = ['있느'];
      before = __sent.length;
      flushOnPause();
      ok('빠름: 미확정 보류 조각은 600ms 에 보내지 않는다', __sent.length === before);
      resetStream();
      // (2) 보통(1.1s): 확정된 짧은 조각은 쉼 기준(1.1초)을 더 기다리지 않고 FINAL_GRACE(550ms) 뒤에 보낸다
      speedKey = 'normal'; applySpeedUi();
      resetStream();
      rstate.changedAt = Date.now() - 400;
      heldWords = ['솟는'];
      rstate.finalPending = true;
      before = __sent.length;
      flushOnPause();
      ok('보통: 확정 토막은 400ms 에서는 기다린다', __sent.length === before);
      rstate.changedAt = Date.now() - 600;
      flushOnPause();
      ok('보통: 확정 토막은 600ms 에 보낸다(1.1초 더 기다리지 않음)', __sent.length === before + 1,
         JSON.stringify(__sent.slice(before).map(function(p){ return p.text; })));
      resetStream();
      // (3) 문장 끝 모드: 확정(finalPending) 뒤 1.3초가 아니라 550ms 에 보낸다
      speedKey = 'final'; applySpeedUi();
      resetStream();
      rstate.words = norm('마지막 남은 말이 여기 있습니다').split(' ');
      rstate.sentCount = 0;
      rstate.finalPending = true;
      rstate.changedAt = Date.now() - 600;
      before = __sent.length;
      flushOnPause();
      ok('문장 끝: 확정 뒤 600ms 에 보낸다(FINAL_GRACE 550ms)', __sent.length === before + 1,
         JSON.stringify(__sent.slice(before).map(function(p){ return p.text; })));
      resetStream();
      speedKey = 'fast'; applySpeedUi();
    })();

    // --- 13c. v5.4 배치 묶기: 1건은 단건, 2~4건은 items 배열(문장은 합치지 않음), 5건 넘으면 4+나머지 ---
    (function(){
      queue.length = 0; pumping = false;
      function Q(t){ return { action: 'translate', text: t, src: 'ko', tgt: 'en' }; }
      queue.push(Q('혼자 온 문장입니다'));
      ok('큐에 1건이면 배치 없음(단건 즉시)', takeBatchItems() === null && queue.length === 1);
      queue.push(Q('둘째 문장입니다')); queue.push(Q('셋째 문장입니다')); queue.push(Q('넷째 문장입니다'));
      const b = takeBatchItems();
      ok('4건은 한 배치로 묶인다', Array.isArray(b) && b.length === 4, JSON.stringify(b && b.length));
      ok('배치 순서 유지', b && b[0].text === '혼자 온 문장입니다' && b[1].text === '둘째 문장입니다' && b[2].text === '셋째 문장입니다' && b[3].text === '넷째 문장입니다');
      ok('배치 뒤 큐 비움', queue.length === 0);
      for (let k = 1; k <= 6; k++) queue.push(Q('밀린 문장 ' + k + '번째'));
      const b2 = takeBatchItems();
      ok('6건이면 최대 4건만 배치', b2 && b2.length === 4 && queue.length === 2, 'batch=' + (b2 && b2.length) + ' q=' + queue.length);
      b2.shift(); queue.shift(); queue.shift();
      queue.length = 0;
      queue.push({ action: 'clear' }); queue.push(Q('번역이 아닌 항목이 앞에 있음'));
      ok('translate 가 아닌 항목이 앞이면 배치하지 않음', takeBatchItems() === null && queue.length === 2);
      queue.length = 0;
      const payload = buildBatchPayload([{ text: '첫 문장', src: 'ko', tgt: 'en' }, { text: 'Second one', src: 'en', tgt: 'ko' }]);
      ok('배치 본문 action translate + items 배열', payload.action === 'translate' && Array.isArray(payload.items) && payload.items.length === 2);
      ok('배치 items 는 문장별 객체(합치지 않음)', payload.items[0].text === '첫 문장' && payload.items[1].text === 'Second one' && payload.text === undefined);
      ok('배치 항목에 방향 src/tgt', payload.items[0].src === 'ko' && payload.items[0].tgt === 'en' && payload.items[1].src === 'en' && payload.items[1].tgt === 'ko');
      // 한→영 항목이 있으면 오늘 설교 용어를 배치에 함께 싣는다
      const inp = document.getElementById('glossInput');
      inp.value = '딤낫 세라=Timnath-serah';
      const p2 = buildBatchPayload([{ text: '딤낫 세라 입니다', src: 'ko', tgt: 'en' }]);
      ok('배치에 오늘 설교 용어 포함', Array.isArray(p2.glossary) && p2.glossary.length === 1);
      inp.value = '';
      queue.length = 0; pumping = false;
    })();

    // --- 14. 글자 수 기준도 단계마다 다르다 ---
    (function(){
      function setPend(txt){ resetStream(); rstate.words = norm(txt).split(' '); rstate.sentCount = 0; rstate.changedAt = Date.now(); }
      // 구두점 경계가 12자 안쪽에 있으면 초고속은 그 자리에서 끊는다
      speedKey = 'turbo'; applySpeedUi();
      setPend('하나님은 사랑이십니다. 우리를 구원하셨습니다. 이제 우리가');
      const before = __sent.length;
      flushByLength();
      const chunk = __sent.length > before ? __sent[before].text : '';
      ok('초고속: 문장 끝 경계에서 끊는다', chunk === '하나님은 사랑이십니다.', 'chunk=' + chunk);
      ok('초고속 조각은 상한 20자 이내', chunk.length <= SPEEDS.ko.turbo.hardChars, 'len=' + chunk.length);
      ok('초고속은 이어서 다음 조각도 보낸다', __sent.length > before + 1 && __sent[before + 1].text === '우리를 구원하셨습니다.', JSON.stringify(__sent.slice(before).map(function(p){ return p.text; })));
      // 같은 문장을 여유(45자)로 두면 더 길게 붙여 보낸다
      speedKey = 'slow'; applySpeedUi();
      setPend('하나님은 사랑이십니다. 우리를 구원하셨습니다. 이제 우리가 그 사랑 안에 함께 살아가며 주님께 영광을');
      const b2 = __sent.length;
      flushByLength();
      const ch2 = __sent.length > b2 ? __sent[b2].text : '';
      ok('여유: 더 긴 조각으로 보낸다', ch2.length > chunk.length && ch2.length <= SPEEDS.ko.slow.hardChars,
         'len=' + ch2.length + ' chunk=' + ch2);
      speedKey = 'fast'; applySpeedUi();
      resetStream();
    })();

    // --- 15. 방향 전환 안내 문구가 고른 단계를 보여 준다 ---
    (function(){
      wantActive = false;
      speedKey = 'slow'; applySpeedUi();
      setMode('en2ko');
      ok('영→한 전환 안내에 단계 이름', stateText.textContent.indexOf('영→한') >= 0 &&
         stateText.textContent.indexOf('여유') >= 0, 'state=' + stateText.textContent);
      speedKey = 'turbo'; applySpeedUi();
      setMode('ko2en');
      ok('한→영 전환 안내에 단계 이름', stateText.textContent.indexOf('한→영') >= 0 &&
         stateText.textContent.indexOf('초고속') >= 0, 'state=' + stateText.textContent);
      // 듣는 중 전환 (rec 이 없으면 실제 stop 없이 안내 문구만 확인)
      speedKey = 'normal'; applySpeedUi();
      const savedRec = rec;
      rec = null;
      wantActive = true;
      setMode('en2ko');
      ok('듣는 중 전환 안내에 단계 이름', stateText.textContent.indexOf('영→한') >= 0 &&
         stateText.textContent.indexOf('보통') >= 0, 'state=' + stateText.textContent);
      rec = savedRec;
      wantActive = false;
      speedKey = 'fast'; applySpeedUi();
      setMode('ko2en');
    })();

    // --- 16. 오늘 설교 용어: 저장·파싱·전송 페이로드 ---
    (function(){
      setMode('ko2en');
      const inp = document.getElementById('glossInput');
      inp.value = '딤낫 세라=Timnath-serah\n길갈=Gilgal\n# 메모\n형식없음';
      store.set('glossary', inp.value);
      refreshGlossaryUi();
      ok('용어 개수 배지', document.getElementById('glossCount').textContent.indexOf('2') === 0,
         'text=' + document.getElementById('glossCount').textContent);
      ok('형식 오류 안내', document.getElementById('glossStatus').textContent.indexOf('형식 확인 1줄') >= 0,
         document.getElementById('glossStatus').textContent);
      sendChunk('딤낫 세라에서 길갈로 갑니다');
      const p = __sent[__sent.length-1];
      ok('한→영 전송에 glossary 포함', Array.isArray(p.glossary) && p.glossary.length === 2, JSON.stringify(p.glossary));
      eq('glossary 항목', p.glossary[0], { ko: '딤낫 세라', en: 'Timnath-serah' });
      setMode('en2ko');
      sendChunk('Let us go to Gilgal.');
      const q = __sent[__sent.length-1];
      ok('영→한 전송에는 glossary 없음', q.glossary === undefined, JSON.stringify(q.glossary));
      setMode('ko2en');
      inp.value = '';
      store.set('glossary', '');
      refreshGlossaryUi();
      eq('비었을 때 배지 0개', document.getElementById('glossCount').textContent, '0개');
    })();

    // --- 17. 번역 엔진 배지 (ping) ---
    (function(){
      showEngineStatus({ ok: true, openaiConfigured: true });
      eq('OpenAI 설정 시 배지 문구', document.getElementById('engineBadge').textContent, 'OpenAI 설교 통역');
      ok('OpenAI 배지 클래스', document.getElementById('engineBadge').classList.contains('openai') &&
         !document.getElementById('engineBadge').classList.contains('google'));
      showEngineStatus({ ok: true, openaiConfigured: false });
      eq('무료 설정 시 배지 문구', document.getElementById('engineBadge').textContent, '무료 번역');
      ok('무료 배지 클래스', document.getElementById('engineBadge').classList.contains('google') &&
         !document.getElementById('engineBadge').classList.contains('openai'));
      showEngineStatus(null);
      eq('확인 실패 배지 문구', document.getElementById('engineBadge').textContent, '번역 엔진 확인 실패');
      ok('실패 배지 클래스', document.getElementById('engineBadge').classList.contains('off'));
      ok('배지에 ping 상태 반영 함수 있음', typeof loadEngineStatus === 'function' && typeof showEngineStatus === 'function');
    })();

    // --- 18. 실제 main 방 기록 패턴 재현: 겹친 창·다시 보낸 창·긴 확정 ---
    (function(){
      setMode('ko2en'); speedKey = 'fast'; applySpeedUi();
      rec = buildRecognition(); wantActive = true; rec.onstart(); resetStream(); __sent.length = 0;
      function feed(txt, isFinal){
        rec.onresult({ resultIndex: 0, results: __mkResults([{ text: txt, final: !!isFinal }]) });
      }
      function idleFlush(){ rstate.changedAt = Date.now() - 5000; flushOnPause(); }
      const W0 = '거리가 먼 그룹에서는 33%였는데 말씀을 적극적으로 읽고 믿고 살아가는 그룹에서는 55%가 저한테는 굉장히 중요하게 여깁니다 대답을 한 거예요 자이 통계에서 깨달을 수 있는 결론이';
      feed(W0, false); idleFlush(); feed(W0, true); idleFlush();
      const s1 = __sent.map(function(p){ return p.text; });
      ok('긴 확정(100자, 마침표 없음)이 여러 조각으로 나뉜다', s1.length >= 2, JSON.stringify(s1));
      ok('어떤 조각도 hardChars 이하', s1.every(function(t){ return t.length <= SPEEDS.ko.fast.hardChars; }), JSON.stringify(s1.map(function(t){ return t.length; })));
      ok('나뉜 조각을 이어 붙이면 원문 그대로', s1.join(' ') === W0, s1.join(' '));
      // 실제 기록의 꼬리 조각들: 창을 겹쳐 보내고, 줄였다 늘리고, '있느' → '있느냐' 로 이어진다
      __sent.length = 0; resetStream();
      const seqs = [
        ['뭘까요 하나님 말씀을 귀하게 여기고', false],
        ['뭘까요 하나님 말씀을 귀하게 여기고 가까이하는 신앙은요 내가', false],
        ['어떠한 가치', false],
        ['있느', true],
        ['있느냐', true],
        ['뭘까요 하나님 말씀을 귀하게 여기고 가까이하는 신앙은요 내가 어떠한 가치를 두고 살아가고', false],
        ['뭘까요 하나님 말씀을 귀하게 여기고 가까이하는 신앙은요 내가 어떠한 가치를 두고 살아가고 있느냐', true]
      ];
      seqs.forEach(function(it, k){
        feed(it[0], it[1]);
        if (k === 0 || k === 1) idleFlush();   // 실제 음성 흐름처럼 다음 창이 곧바로 이어짐
      });
      idleFlush();
      const pieces = __sent.map(function(p){ return p.text; });
      const joined = pieces.join(' ');
      ok('창을 겹쳐 보내도 같은 말을 두 번 보내지 않는다', joined.indexOf('뭘까요 하나님') === joined.lastIndexOf('뭘까요 하나님'), 'joined=' + joined);
      ok('단어 중간 조각(있느)을 따로 보내지 않는다', joined.indexOf('있느 ') < 0 && joined.indexOf('있느냐') >= 0, 'joined=' + joined);
      ok('겹친 창의 모든 말이 빠지지 않고 한 번씩 들어간다',
         joined === '뭘까요 하나님 말씀을 귀하게 여기고 가까이하는 신앙은요 내가 어떠한 가치를 두고 살아가고 있느냐', 'joined=' + joined);
      ok('한 조각 30자 이하(빠름)', pieces.every(function(t){ return t.length <= SPEEDS.ko.fast.hardChars; }), JSON.stringify(pieces));
      wantActive = false; rec = null; resetStream();
    })();

    // --- 19. 같은 인덱스 중간결과가 늘거나 앞 단어가 교정돼도 이미 보낸 부분은 다시 안 보낸다 ---
    (function(){
      setMode('ko2en'); speedKey = 'fast'; applySpeedUi();
      rec = buildRecognition(); wantActive = true; rec.onstart(); resetStream(); __sent.length = 0;
      function interim(txt){ rec.onresult({ resultIndex: 0, results: __mkResults([{ text: txt, final: false }]) }); }
      interim('젊었을 때는요 밥심으로 살고 나이가 들면 약심으로 산다고들 합니다 건강하십니까 여러분');
      const first = __sent.map(function(p){ return p.text; }).join(' ');
      interim('젊었을 때는요 전교인 밥심으로 살고 나이가 들면 약심으로 산다고들 합니다 건강하십니까 여러분');
      interim('젊었을 때는요 종교인 밥심으로 살고 나이가 들면 약심으로 산다고들 합니다 건강하십니까 여러분');
      const after = __sent.map(function(p){ return p.text; }).join(' ');
      ok('교정 반복에도 같은 머리말을 다시 보내지 않는다',
         (after.split('젊었을').length - 1) <= (first.split('젊었을').length - 1) + 1, 'first=' + first + ' | after=' + after);
      ok('전체 재전송 없음', after.length < 160, 'len=' + after.length);
      wantActive = false; rec = null; resetStream();
    })();

    // --- 20. 긴 글은 문장 단위로 나눠 각각 따로 보낸다 ---
    (function(){
      setMode('ko2en'); __sent.length = 0;
      sendChunk('하나님께서 우리를 사랑하셔서 아들을 보내 주셨습니다. 우리가 그를 믿으면 영생을 얻습니다. 오늘도 은혜 가운데 함께 기도하시겠습니다. 우리 주 예수 그리스도의 이름으로 기도합니다.');
      const pieces = __sent.map(function(p){ return p.text; });
      ok('긴 글 문장 단위로 나뉨(4조각)', pieces.length === 4, JSON.stringify(pieces));
      ok('각 조각이 문장 끝을 가진다', pieces.every(function(p){ return /[.!?]$/.test(p); }), JSON.stringify(pieces));
      ok('조각 길이 제한 이내', pieces.every(function(p){ return p.length <= LONG_SPLIT_CHARS; }));
    })();

    // --- 21. 오류·종료·워치독 충돌 뒤에도 듣는 중이면 반드시 재시작한다 ---
    (function(){
      const oldST = setTimeout, oldCT = clearTimeout;
      let timers = [], tid = 0;
      setTimeout = function(fn, ms){ const id = ++tid; timers.push({ id: id, fn: fn }); return id; };
      clearTimeout = function(id){ timers = timers.filter(function(t){ return t.id !== id; }); };
      function runTimers(){ let guard = 0; while (timers.length && guard++ < 50) { const t = timers.shift(); t.fn(); } }

      setMode('ko2en');
      rec = buildRecognition(); wantActive = true; starting = false; rec.onstart();
      // network 오류 → onend → 자동 재시작
      rec.onerror({ error: 'network' });
      ok('network 오류 안내 문구', errBox.textContent.indexOf('인터넷') >= 0, errBox.textContent);
      const before = rec.startCount;
      rec.onend();
      ok('onend 뒤 재시작 예약', timers.length > 0);
      ok('재시작 상태 표시(자동 재시작 횟수)', stateText.textContent.indexOf('자동 재시작') >= 0, stateText.textContent);
      ok('재시작 중 점 표시 conn', pulse.className.indexOf('conn') >= 0, pulse.className);
      runTimers();
      ok('재시작 start 호출', rec.startCount === before + 1);
      ok('재시작 후 듣는 중 표시', pulse.className.indexOf('live') >= 0);

      // no-speech → onend → 재시작
      rec.onerror({ error: 'no-speech' });
      rec.onend();
      ok('no-speech 뒤에도 재시작 예약', timers.length > 0);
      runTimers();
      ok('no-speech 뒤 start 호출', rec.startCount === before + 2);

      // 워치독 abort → onend 동시 충돌
      lastResultAt = Date.now() - WATCHDOG_SILENCE_MS - 1000;
      const stopBefore = rec.stopCount;
      ok('워치독 발동', watchdogCheck(Date.now()) === true);
      ok('워치독이 abort 호출', rec.stopCount > stopBefore);
      runTimers();
      ok('충돌 뒤에도 재시작됨', rec.startCount >= before + 3, 'starts=' + rec.startCount);

      // start() 가 계속 실패(InvalidStateError) → 3번 뒤 인식기 객체를 새로 만든다
      const stuck = rec;
      stuck.start = function(){ throw new Error('InvalidStateError'); };
      restartFails = 0; wantActive = true;
      scheduleRestart(0);
      runTimers();
      ok('start 3회 실패 뒤 인식기 새로 만듦', rec !== stuck && !!rec, 'same=' + (rec === stuck));
      ok('새 인식기가 듣기 시작', !!rec && rec.startCount === 1 && wantActive);

      // 시작했는데 onstart 가 오지 않는 경우 → 워치독이 새로 만든다
      const stuck2 = rec;
      wantActive = true; starting = true; startingAt = Date.now() - 20000; recStartedAt = Date.now(); lastResultAt = Date.now();
      ok('onstart 지연도 워치독이 복구', watchdogCheck(Date.now()) === true && rec !== stuck2);
      wantActive = false; rec = null; resetStream();
      setTimeout = oldST; clearTimeout = oldCT;
    })();

    // --- 22. 크롬이 결과 배열을 새로 시작(인덱스 재사용)해도 새 결과를 건너뛰지 않는다 ---
    (function(){
      setMode('ko2en'); speedKey = 'fast'; applySpeedUi();
      rec = buildRecognition(); wantActive = true; rec.onstart(); resetStream(); __sent.length = 0;
      rec.onresult({ resultIndex: 0, results: __mkResults([{ text: '첫 번째 문장입니다 여러분', final: true }]) });
      rec.onresult({ resultIndex: 1, results: __mkResults([{ text: '첫 번째 문장입니다 여러분', final: true }, { text: '두 번째 문장입니다 여러분', final: true }]) });
      const before = __sent.length;
      // 배열이 다시 index 0 부터 시작(예전에는 watermark 에 막혀 건너뛰었음)
      rec.onresult({ resultIndex: 0, results: __mkResults([{ text: '세 번째 새 문장이 시작됩니다', final: true }]) });
      ok('결과 배열이 되감겨도 새 문장을 보낸다', __sent.length === before + 1 && __sent[__sent.length - 1].text === '세 번째 새 문장이 시작됩니다',
         JSON.stringify(__sent.map(function(p){ return p.text; })));
      ok('되감긴 배열에서도 앞 문장을 다시 보내지 않는다', __sent.map(function(p){ return p.text; }).join(' ').split('첫 번째 문장입니다 여러분').length === 2,
         JSON.stringify(__sent.map(function(p){ return p.text; })));
      wantActive = false; rec = null; resetStream();
    })();

    // --- 23. 크롬 창이 줄거나/다시 늘거나/교체돼도 보낼 말을 잃지 않는다(스킵 방지) ---
    (function(){
      setMode('ko2en'); speedKey = 'slow'; applySpeedUi();   // 쉼 1.6초: 창이 줄었다 늘었다 하는 동안 아무것도 안 나가게
      rec = buildRecognition(); wantActive = true; rec.onstart(); resetStream(); __sent.length = 0;
      function feed(txt, isFinal){ rec.onresult({ resultIndex: 0, results: __mkResults([{ text: txt, final: !!isFinal }]) }); }
      feed('성도인 우리가 어떻게든 기회를 만들어서', false);
      // 크롬이 갑자기 짧은 창만 다시 보낸다(예전 코드는 이때 뒤쪽 말을 잃었다)
      feed('어떻게든 기회를', false);
      // 다시 앞부터 늘어난 창
      feed('성도인 우리가 어떻게든 기회를 만들어서 성경을 읽고 묵상하는', false);
      // 한 번 더 같은 창(중복)
      feed('성도인 우리가 어떻게든 기회를 만들어서 성경을 읽고 묵상하는', false);
      feed('성도인 우리가 어떻게든 기회를 만들어서 성경을 읽고 묵상하는 목적이', true);
      flushAll();
      const joined = __sent.map(function(p){ return p.text; }).join(' ');
      ok('창이 줄었다 늘어도 말을 잃지 않는다',
         joined === '성도인 우리가 어떻게든 기회를 만들어서 성경을 읽고 묵상하는 목적이', 'joined=' + joined);
      ok('줄어든 창을 다시 보낼 때 같은 말을 반복하지 않는다', joined.split('성도인 우리가').length === 2, 'joined=' + joined);
      wantActive = false; rec = null; resetStream(); speedKey = 'fast'; applySpeedUi();
    })();

    // --- 24. 짧은 조각('솟는', '통해 가지고')은 다음 창과 이어 붙여 단어 중간에서 잘리지 않는다 ---
    (function(){
      setMode('ko2en'); speedKey = 'fast'; applySpeedUi();
      rec = buildRecognition(); wantActive = true; rec.onstart(); resetStream(); __sent.length = 0;
      function feed(txt, isFinal){ rec.onresult({ resultIndex: 0, results: __mkResults([{ text: txt, final: !!isFinal }]) }); }
      feed('그 말씀으로 나 자신을 바라보는 눈을 열어가는 시간이 되기를 한번 소망해 보는 거죠 그래서 2027년도부터', true);
      feed('솟는', true);
      feed('그 말씀으로 나 자신을 바라보는 눈을 열어가는 시간이 되기를 한번 소망해 보는 거죠 그래서 2027년도부터 우리 교회는요 날마다 솟는 샘물이 나는 큐티', false);
      feed('을 열어 주셨다면 내년도 이제 곧 다가올 2027년도에는요', true);
      feed('을 열어 주셨다면 내년도 이제 곧 다가올 2027년도에는요', true);
      flushAll();
      const joined = __sent.map(function(p){ return p.text; }).join(' ');
      ok('짧은 조각이 꼬리에 붙어 한 번만 나온다', joined.split('솟는').length === 2, 'joined=' + joined);
      ok('같은 확정 창을 여러 번 보내도 한 번만 나온다', joined.split('을 열어 주셨다면').length === 2, 'joined=' + joined);
      ok('모든 말이 순서대로 들어간다',
         joined === '그 말씀으로 나 자신을 바라보는 눈을 열어가는 시간이 되기를 한번 소망해 보는 거죠 그래서 2027년도부터 우리 교회는요 날마다 솟는 샘물이 나는 큐티 을 열어 주셨다면 내년도 이제 곧 다가올 2027년도에는요', 'joined=' + joined);
      wantActive = false; rec = null; resetStream();
    })();

    // --- 24b. 결과가 뒤섞여 와도(앞선 창 다시 보내며 뒤에 새 말) 말을 잃지 않는다 (기록 seq 57~68 패턴) ---
    (function(){
      setMode('ko2en'); speedKey = 'fast'; applySpeedUi();
      rec = buildRecognition(); wantActive = true; rec.onstart(); resetStream(); __sent.length = 0;
      function feed(txt, isFinal){ rec.onresult({ resultIndex: 0, results: __mkResults([{ text: txt, final: !!isFinal }]) }); }
      function idleFlush(){ rstate.changedAt = Date.now() - 5000; flushOnPause(); }
      const A1 = '그 말씀으로 나 자신을 바라보는 눈을 열어가는 시간이 되기를 한번 소망해 보는 거죠 그래서 2027년도부터';
      const A2 = A1 + ' 우리 교회는요 날마다 솟는 샘물이 나는 큐티';
      const A3 = A2 + ' 교제를 통해 가지고';
      const BW = '을 열어 주셨다면 내년도 이제 곧 다가올 2027년도에는요';
      feed(A1, true); idleFlush();
      feed('솟는', true);
      feed(A2, false);
      feed(BW, true);
      feed(BW, true);
      feed(A3, false);
      feed(BW, true);
      idleFlush(); flushAll();
      const pieces = __sent.map(function(p){ return p.text; });
      const joined = pieces.join(' ');
      ok('뒤섞인 창에서도 솟는/을 열어 주셨다면 이 한 번씩', joined.split('솟는').length === 2 && joined.split('을 열어 주셨다면').length === 2, 'joined=' + joined);
      ok('뒤에 붙인 새 말(교제를 통해 가지고)도 잃지 않는다', joined.indexOf('교제를 통해 가지고') >= 0, 'joined=' + joined);
      ok('한 조각 30자 이하', pieces.every(function(t){ return t.length <= SPEEDS.ko.fast.hardChars; }), JSON.stringify(pieces));
      wantActive = false; rec = null; resetStream();
    })();

    // --- 25. 대기열은 평소에 문장을 버리지 않는다(480자 넘어도 유지, 6000자 비상 상한만) ---
    (function(){
      queue.length = 0;
      for (let k = 0; k < 20; k++) queue.push({ action: 'translate', text: '대기 중인 문장 스무 개가 여기 들어갑니다 ' + k, src: 'ko', tgt: 'en' });
      trimBacklog();
      ok('480자 넘어도 문장을 버리지 않는다', queue.length === 20, 'q=' + queue.length);
      for (let k = 0; k < 300; k++) queue.push({ action: 'translate', text: '아주 긴 비상 대기 문장이 여기에 계속 쌓입니다 정말입니다', src: 'ko', tgt: 'en' });
      trimBacklog();
      ok('비상 상한(6000자)을 넘으면 그때만 오래된 것부터 정리', queue.length > 0 && queue.length < 320, 'q=' + queue.length);
      queue.length = 0; pumping = false;
    })();

    // --- 26. 마침표 없는 긴 한국어 글도 자연 경계에서 여러 조각으로 나뉜다 ---
    (function(){
      setMode('ko2en'); __sent.length = 0;
      const long = '거리가 먼 그룹에서는 33%였는데 말씀을 적극적으로 읽고 믿고 살아가는 그룹에서는 55%가 저한테는 굉장히 중요하게 여깁니다 대답을 한 거예요 자이 통계에서 깨달을 수 있는 결론이 뭘까요 하나님 말씀을 귀하게 여기고 가까이하는 신앙은요 내가 어떠한 가치를 두고 살아가고 있느냐';
      const parts = splitLongText(long);
      ok('마침표 없는 긴 글도 여러 조각으로 나뉜다', parts.length >= 3, JSON.stringify(parts));
      ok('각 조각 48자 이하', parts.every(function(t){ return t.length <= FLUSH_HARD_CHARS; }), JSON.stringify(parts.map(function(t){ return t.length; })));
      ok('나눈 조각 이어 붙이면 원문 그대로', parts.join(' ') === long);
      ok('조각이 어절 경계에서 끝난다(단어 중간 잘림 없음)', parts.every(function(t){ return long.indexOf(t) >= 0; }));
      sendChunk(long);
      ok('sendChunk 도 같은 조각으로 보낸다', __sent.length === parts.length, 'sent=' + __sent.length + ' parts=' + parts.length);
    })();

    // --- 27. 방송실 화면 버전 표기 ---
    (function(){
      ok('버전 상수 v5.5', HOST_VERSION === 'v5.5', HOST_VERSION);
      ok('헤더 버전 배지 존재', !!document.getElementById('verBadge'));
    })();

    // --- 28. v5.5: 크롬 중간 인식이 단어를 고쳐 보내도 한국어 원문에 중복이 남지 않는다 (스크린샷 4패턴) ---
    (function(){
      setMode('ko2en'); speedKey = 'fast'; applySpeedUi();
      function runFlow(windows, opts){
        opts = opts || {};
        rec = buildRecognition(); wantActive = true; rec.onstart(); resetStream(); __sent.length = 0;
        lastSent = { text: '', at: 0 };
        for (let k = 0; k < windows.length; k++) {
          if (windows[k] === 'IDLE') { rstate.changedAt = Date.now() - 5000; flushOnPause(); continue; }
          rec.onresult({ resultIndex: 0, results: __mkResults([{ text: windows[k], final: !!opts.final }]) });
        }
        flushAll();
        wantActive = false; rec = null;
        return { text: __sent.map(function(p){ return p.text; }).join(' '), pieces: __sent.map(function(p){ return p.text; }) };
      }
      function reusedWords(s){
        const w = s.split(' ').filter(Boolean), seen = {}, out = [];
        for (let i = 0; i < w.length; i++) { if (seen[w[i]]) out.push(w[i]); seen[w[i]] = 1; }
        return out;
      }
      // 앞 단어가 뒤 단어의 앞부분인 '미완성 음절 토막'(예: '성 성경', '질 질문들을', '통 통해서')이 남았는지
      function fragmentLeftovers(s){
        const w = s.split(' ').filter(Boolean), out = [];
        for (let i = 0; i + 1 < w.length; i++) {
          if (/^[가-힣]$/.test(w[i]) && w[i + 1].indexOf(w[i]) === 0) out.push(w[i] + ' ' + w[i + 1]);
        }
        return out;
      }
      function clean(name, got, want){
        ok(name + ' 원문이 정확', got === want, 'got=' + JSON.stringify(got));
        eq(name + ' 단어 반복 0건', reusedWords(got), []);
        eq(name + ' 미완성 음절 토막 0건', fragmentLeftovers(got), []);
      }
      // ① 아니면 성 → 아니면 성경 (v5.4: '아니면 성 아니면 성경')
      const r1 = runFlow(['아니면 성', '아니면 성경']);
      clean('스크린샷① 아니면 성→성경', r1.text, '아니면 성경');
      // ② 찾아야 → 찾아야 됩니다 우리 → 주석이라든지 → 아니면 (v5.4: '찾아야 찾아야 됩니다 우리 우리 주석이라든지 …')
      const r2 = runFlow(['찾아야', '찾아야 됩니다 우리', '찾아야 됩니다 우리 주석이라든지', '찾아야 됩니다 우리 주석이라든지 아니면']);
      clean('스크린샷② 찾아야/우리/주석이라든지', r2.text, '찾아야 됩니다 우리 주석이라든지 아니면');
      const r2b = runFlow(['찾아야', 'IDLE', '찾아야 됩니다 우리', 'IDLE', '찾아야 됩니다 우리 주석이라든지 아니면']);
      clean('스크린샷②(중간 쉼 포함)', r2b.text, '찾아야 됩니다 우리 주석이라든지 아니면');
      // ③ 연 → 연구원 → 묵 → 묵상으로 → 할 때 → 외 → 외부에서 → 소 → 소스를 (v5.4: '연 연… 묵 … 때 때는 … 외 외부에 … 소 소스를')
      const r3 = runFlow(['연', '연구원', '연구원 묵', '연구원 묵상으로', '연구원 묵상으로 할 때', '연구원 묵상으로 할 때 외',
        '연구원 묵상으로 할 때 외부에서', '연구원 묵상으로 할 때 외부에서 소', '연구원 묵상으로 할 때 외부에서 소스를']);
      clean('스크린샷③ 연/묵/외/소 미완성 음절', r3.text, '연구원 묵상으로 할 때 외부에서 소스를');
      // ④ 그런데 → 그 → 간 → 간편 → 간편한 → 질 → 간편한 질문들을 → 통 → 통해서 (v5.4: '그런데 그런데 그 그 간 그 간편 … 통 통해서')
      const r4 = runFlow(['그런데', '그런데 그', '그런데 그 간', '그런데 그 간편', '그런데 그 간편한',
        '그런데 그 간편한 질', '그런데 그 간편한 질문들을', '그런데 그 간편한 질문들을 통', '그런데 그 간편한 질문들을 통해서']);
      clean('스크린샷④ 그/간/질/통 가운데 중복', r4.text, '그런데 그 간편한 질문들을 통해서');
      // 조각 창이 겹쳐 들어와도('그런데 그' 다음 '그 간' 다음 '간편한 질' …) 쌓이지 않는다
      const r4b = runFlow(['그런데 그', '그 간', '간편한 질', '간편한 질문들을 통', '통해서']);
      clean('스크린샷④(겹친 조각 창)', r4b.text, '그런데 그 간편한 질문들을 통해서');
      // ⑤ 이미 보낸 구절이 크롬에서 다시 넘어와도 재전송하지 않는다
      const r5 = runFlow(['아니면 성경', 'IDLE', '아니면 성경', '아니면 성경']);
      clean('보낸 꼬리와 겹치는 재전송 무시', r5.text, '아니면 성경');
      ok('보낸 구절 재전송 시 전송 조각 1개', r5.pieces.length === 1, JSON.stringify(r5.pieces));
      // ⑥ 한 단어에서 이어지는 새 창('찾아야' 로 보낸 뒤 '찾아야 됩니다')은 꼬리와 겹쳐도 새 단어만 남는다
      const r6 = runFlow(['찾아야', 'IDLE', '찾아야 됩니다']);
      clean('한 단어 이어진 새 창', r6.text, '찾아야 됩니다');
      wantActive = false; rec = null; resetStream();
      speedKey = 'fast'; applySpeedUi();
    })();

    // --- 29. v5.5: 말하는 중 길이로 자를 때 끝 미완성 단어(1음절)는 먼저 보내지 않는다 ---
    (function(){
      setMode('ko2en'); speedKey = 'fast'; applySpeedUi();
      // 마지막 단어 '통' 이 아직 자라는 1음절 토막 → 앞 단어까지 2단어를 남긴다
      resetStream();
      rstate.words = norm('가나다라마 아자차카타 가나다라마 아자차카타 통').split(' ');
      rstate.sentCount = 0; rstate.changedAt = Date.now();
      const c1 = takeChunkWords(SPEEDS.ko.fast.maxChars, SPEEDS.ko.fast.hardChars);
      ok('1음절 끝 단어일 때는 마지막 2단어를 남긴다', c1 && c1.length === 3, JSON.stringify(c1));
      ok('보낸 조각에 미완성 1음절 단어가 없다', c1 && c1.indexOf('통') < 0 && c1[c1.length - 1] === '가나다라마', JSON.stringify(c1));
      // 마지막 단어가 온전한 단어('통해서')일 때는 마지막 1단어만 남긴다
      resetStream();
      rstate.words = norm('가나다라마 아자차카타 가나다라마 아자차카타 통해서').split(' ');
      rstate.sentCount = 0; rstate.changedAt = Date.now();
      const c2 = takeChunkWords(SPEEDS.ko.fast.maxChars, SPEEDS.ko.fast.hardChars);
      ok('온전한 끝 단어일 때는 마지막 1단어만 남긴다', c2 && c2.length === 4 && c2.indexOf('통해서') < 0, JSON.stringify(c2));
      // flushByLength 로 실제로 잘라 보내도 끝의 미완성 1음절('통')이 먼저 나가지 않는다
      rec = buildRecognition(); wantActive = true; rec.onstart(); resetStream(); __sent.length = 0;
      lastSent = { text: '', at: 0 };
      rec.onresult({ resultIndex: 0, results: __mkResults([{ text: '하나님께서 우리를 사랑하셔서 아들을 보내 주셨습니다 그런데 통', final: false }]) });
      const sentNow = __sent.map(function(p){ return p.text; }).join(' ');
      ok('길이 컷이 끝 미완성 단어 통을 먼저 보내지 않는다', sentNow.indexOf('통') < 0, 'sent=' + JSON.stringify(sentNow));
      ok('길이 컷이 그래도 앞의 완성된 말은 보낸다', __sent.length >= 1, 'sent=' + JSON.stringify(sentNow));
      flushAll();
      ok('쉼/확정 뒤에야 통까지 보낸다', __sent.map(function(p){ return p.text; }).join(' ').indexOf('통') >= 0, JSON.stringify(__sent.map(function(p){ return p.text; })));
      wantActive = false; rec = null; resetStream(); speedKey = 'fast'; applySpeedUi();
    })();

    __out.join('\n');
    """
    code = PRELUDE + hostpre + r"""
    globalThis.__modeBtns = [
      (function(){ const b = mkEl(); b.dataset.mode = 'ko2en'; return b; })(),
      (function(){ const b = mkEl(); b.dataset.mode = 'en2ko'; return b; })()
    ];
    // enqueue 를 가로채 전송 내용만 모은다(실제 fetch 없이)
    """ + src.replace(
        "function enqueue(payload) {\n  queue.push(payload);\n  pump();\n}",
        "function enqueue(payload) { __sent.push(payload); }"
    ) + "\n" + test
    ctx = quickjs.Context()
    try:
        result = ctx.eval(code)
    except quickjs.JSException as e:
        print('JS ERROR:', e)
        sys.exit(1)
    print(result)
    return 'FAIL' not in str(result)

def run_listener():
    src = script_of(ROOT / 'index.html', 'KYSPC 실시간 통역 · 성도용 화면')
    pre = r"""
    const window = {};
    const __voiceList = [
      { name: 'Samantha', lang: 'en-US', voiceURI: 'en-us-samantha' },
      { name: 'Google US English', lang: 'en-US', voiceURI: 'en-us-google' },
      { name: 'Google 한국의', lang: 'ko-KR', voiceURI: 'ko-kr-google' },
      { name: 'Yuna', lang: 'ko-KR', voiceURI: 'ko-kr-yuna' }
    ];
    const speechSynthesis = {
      _q: [], speaking: false,
      getVoices(){ return __voiceList; },
      speak(u){ __speech.push({ text: u.text, lang: u.lang, voice: u.voice ? u.voice.name : null, rate: u.rate }); },
      cancel(){ this._q = []; }
    };
    window.speechSynthesis = speechSynthesis;
    const fetch = async function(url, opt){ return { json: async function(){ return globalThis.__poll; } }; };
    const AbortController = function(){ this.signal = {}; this.abort = function(){}; };
    const SpeechSynthesisUtterance = function(text){ this.text = text; this.lang = ''; this.rate = 1;
      this.pitch = 1; this.volume = 1; this.voice = null; };
    globalThis.__poll = { ok: true, latestSeq: 0, lines: [], interim: null };
    const location2 = location;
    """
    test = r"""
    const __out = [];
    function ok(name, cond, extra){ __out.push((cond ? 'PASS' : 'FAIL') + '  ' + name + (extra ? '  ' + extra : '')); }
    function eq(name, a, b){ ok(name, JSON.stringify(a) === JSON.stringify(b), 'got=' + JSON.stringify(a) + ' want=' + JSON.stringify(b)); }

    // 한→영 자막(영어가 큰 글씨, 한국어가 원문)
    const enLine = { seq: 1, src: 'ko', tgt: 'en', ko: '하나님이 세상을 이처럼 사랑하사', en: 'For God so loved the world' };
    const koLine = { seq: 2, src: 'en', tgt: 'ko', ko: '하나님이 세상을 이처럼 사랑하사', en: 'For God so loved the world' };

    eq('영어 자막 판정', mainFields(enLine).main, 'For God so loved the world');
    eq('영어 자막의 원문', mainFields(enLine).orig, '하나님이 세상을 이처럼 사랑하사');
    eq('한국어 자막 판정', mainFields(koLine).main, '하나님이 세상을 이처럼 사랑하사');
    eq('한국어 자막의 원문', mainFields(koLine).orig, 'For God so loved the world');

    const c1 = makeCard(enLine, false);
    eq('영어 카드 data-lang', c1.dataset.lang, 'en');
    eq('영어 카드 큰 글씨', c1.children[0].textContent, 'For God so loved the world');
    const c2 = makeCard(koLine, false);
    eq('한국어 카드 data-lang', c2.dataset.lang, 'ko');
    eq('한국어 카드 큰 글씨', c2.children[0].textContent, '하나님이 세상을 이처럼 사랑하사');

    // 언어 자동 전환 + 원문 토글 이름
    setLang('ko');
    eq('원문 토글 이름(한국어 자막일 때)', origLabel.textContent, '영어 원문');
    eq('음성 버튼 이름(한국어)', voiceBtn.textContent, '🔊 한국어 음성: OFF');
    ok('음성 목록이 한국어 음성으로', voiceSel.children.some(function(o){ return /ko-KR/.test(o.textContent); })
       && !voiceSel.children.some(function(o){ return /en-US/.test(o.textContent); }),
       'opts=' + voiceSel.children.map(function(o){ return o.textContent; }).join('|'));
    setLang('en');
    eq('원문 토글 이름(영어 자막일 때)', origLabel.textContent, '한국어 원문');
    eq('음성 버튼 이름(영어)', voiceBtn.textContent, '🔊 English Voice: OFF');

    // 폴링 간격·실패 백오프 (v5)
    failCount = 0; idleMs = 0; eq('활성 폴링 600ms', nextDelay(), 600);
    failCount = 2; ok('연속 실패 시 간격을 늘린다', nextDelay() > 600, 'd=' + nextDelay());
    failCount = 0; idleMs = 20000; eq('조용해지면 2초', nextDelay(), 2000);
    idleMs = 70000; eq('더 조용해지면 3초', nextDelay(), 3000);
    failCount = 0; idleMs = 0;

    // TTS 가 문장의 tgt 언어로 말한다
    speechOn = true;
    __speech.length = 0;
    speakText('하나님이 세상을 이처럼 사랑하사', 'ko');
    eq('한국어 TTS 언어', __speech[0].lang, 'ko-KR');
    eq('한국어 TTS 음성', __speech[0].voice, 'Google 한국의');
    speaking = false;
    speakText('For God so loved the world', 'en');
    eq('영어 TTS 언어', __speech[1].lang, 'en-US');
    eq('영어 TTS 음성', __speech[1].voice, 'Samantha');

    // 자막 수신이 언어를 바꾸고 음성 큐에 올린다
    speaking = false; __speech.length = 0; spokenSeqs = new Set(); list.children.length = 0;
    addLine(koLine);
    eq('한국어 자막 수신 후 lang', lang, 'ko');
    eq('한국어 자막 수신 후 표시 언어', voiceBtn.textContent, '🔊 한국어 음성: ON');
    eq('한국어 자막 읽어주기 언어', __speech[__speech.length-1].lang, 'ko-KR');

    // 중간 결과도 언어를 판정한다
    eq('interim 한국어 판정', mainFields({ tgt: 'ko', ko: '사랑이', en: 'love' }).main, '사랑이');

    // --- 음성 속도 0.7x ~ 1.6x (0.1x 단위) ---
    eq('기본 음성 속도', ttsRate, 1);
    eq('기본 속도 배지', rateBadge.textContent, '1.0x');
    eq('내림 0.83 → 0.8', normRate(0.83), 0.8);
    eq('올림 0.86 → 0.9', normRate(0.86), 0.9);
    eq('예전 저장값 0.85 → 0.9', normRate('0.85'), 0.9);
    eq('예전 저장값 0.9 그대로', normRate('0.9'), 0.9);
    eq('예전 저장값 1 그대로', normRate('1'), 1);
    eq('예전 저장값 1.1 그대로', normRate('1.1'), 1.1);
    eq('0.1 단위 간격', [normRate(0.7), normRate(0.8), normRate(1.4), normRate(1.6)], [0.7, 0.8, 1.4, 1.6]);
    eq('하한 0.7', normRate(0.4), 0.7);
    eq('상한 1.6', normRate(2.5), 1.6);
    eq('빈 값은 1.0', normRate(''), 1);

    setRate(1.2);
    eq('1.2 선택 배지', rateBadge.textContent, '1.2x');
    eq('1.2 저장', localStorage.getItem('ki_rate'), '1.2');
    eq('1.2 슬라이더', rateRange.value, '1.2');
    speechOn = true; speaking = false; __speech.length = 0;
    speakText('For God so loved the world', 'en');
    eq('TTS 1.2배속 적용', __speech[__speech.length - 1].rate, 1.2);
    setRate(1.25);
    eq('1.25 → 1.3 (0.1 단위)', ttsRate, 1.3);
    setRate(1.56);
    eq('1.56 → 1.6 (상한)', ttsRate, 1.6);
    setRate(0.63);
    eq('0.63 → 0.7 (하한)', ttsRate, 0.7);
    setRate(0.7);
    speaking = false; __speech.length = 0;
    speakText('하나님이 세상을 이처럼 사랑하사', 'ko');
    eq('TTS 0.7배속 적용', __speech[__speech.length - 1].rate, 0.7);
    eq('TTS 언어는 그대로 한국어', __speech[__speech.length - 1].lang, 'ko-KR');
    setRate(1.0);
    eq('원래 1.0 으로 복귀', rateBadge.textContent, '1.0x');

    __out.join('\n');
    """
    code = PRELUDE + pre + src + "\n" + test
    ctx = quickjs.Context()
    try:
        result = ctx.eval(code)
    except quickjs.JSException as e:
        print('JS ERROR (index):', e)
        sys.exit(1)
    print(result)
    return 'FAIL' not in str(result)

def run_static():
    """HTML 자체에 박혀 있는 컨트롤(5단계 선택, 속도 슬라이더·버튼)이 요구대로 있는지."""
    out = []
    def ok(name, cond, extra=''):
        out.append(('PASS' if cond else 'FAIL') + '  ' + name + (('  ' + extra) if extra else ''))

    # 2026-12-20부터 host.html 은 AI 음성인식+번역 기본 화면 — 이전 v5.5(크롬 음성인식)는 host-v55.html 에 보관
    host_v55 = (ROOT / 'host-v55.html').read_text(encoding='utf-8')
    m = re.search(r'<select id="speedSel">(.*?)</select>', host_v55, re.S)
    opts = re.findall(r'<option value="([^"]+)">([^<]+)</option>', m.group(1)) if m else []
    ok('방송실 속도 선택 5개', len(opts) == 5, 'opts=' + repr(opts))
    ok('방송실 속도 값 순서', [o[0] for o in opts] == ['turbo', 'fast', 'normal', 'slow', 'final'], repr([o[0] for o in opts]))
    labels = ' | '.join(o[1] for o in opts)
    for word in ['0.3초', '0.5초', '1.1초', '1.6초', '문장 끝']:
        ok('방송실 선택지에 ' + word, word in labels, labels)
    ok('기본값 빠름 표시', '기본' in labels)
    ok('현재 단계 배지', 'id="speedChip"' in host_v55)
    ok('방송실 오늘 설교 용어 패널', 'id="glossPanel"' in host_v55 and 'id="glossInput"' in host_v55 and 'id="glossCount"' in host_v55)
    ok('용어 패널은 접이식 details', re.search(r'<details[^>]*id="glossPanel"', host_v55) is not None)
    ok('용어 예시 안내', '딤낫 세라=Timnath-serah' in host_v55 and '길갈=Gilgal' in host_v55)
    ok('용어 지우기 버튼', 'id="glossClear"' in host_v55)
    ok('번역 엔진 배지 요소', 'id="engineBadge"' in host_v55)
    ok('ping 으로 엔진 상태 확인', "?api=ping" in host_v55 and 'loadEngineStatus' in host_v55 and 'openaiConfigured' in host_v55)
    ok('배지 문구 OpenAI 설교 통역 / 무료 번역', 'OpenAI 설교 통역' in host_v55 and '무료 번역' in host_v55)
    ok('번역 타임아웃 8000ms', 'TRANSLATE_TIMEOUT_MS = 8000' in host_v55)
    ok('대기열 비상 상한 유지', 'QUEUE_MAX_CHARS = 6000' in host_v55 and 'trimBacklog' in host_v55)
    ok('음성 인식 워치독', 'watchdogCheck' in host_v55 and 'WATCHDOG_SILENCE_MS = 20000' in host_v55 and 'WATCHDOG_MAX_SESSION_MS' in host_v55)
    ok('대기열 문장 병합 없음(뭉침 방지)', 'MERGE_FRAGMENT_MAX' not in host_v55 and 'takeNextItem' in host_v55)
    ok('긴 글 문장·어미 단위 분할', 'splitLongText' in host_v55 and 'LONG_SPLIT_CHARS = 64' in host_v55 and 'splitWordsToChunks' in host_v55)
    ok('인식 텍스트 단어 누적·겹침 정렬(중복·스킵 방지)', 'mergeHypothesis' in host_v55 and 'alignWords' in host_v55 and 'wordNear' in host_v55 and 'heldWords' in host_v55)
    ok('방송실 화면 버전 표기', 'HOST_VERSION' in host_v55 and 'id="verBadge"' in host_v55 and "HOST_VERSION = 'v5.5'" in host_v55)
    ok('v5.5 보낸 꼬리 교체·미완성 단어 보류 구조', 'anchorAtSentTail' in host_v55 and 'tailW' in host_v55 and 'reserve' in host_v55 and 'wordScore' in host_v55)
    ok('v5.4 병렬 배치 구조', 'BATCH_MAX_ITEMS = 4' in host_v55 and 'BATCH_TIMEOUT_MS' in host_v55 and 'takeBatchItems' in host_v55 and 'buildBatchPayload' in host_v55 and 'addLogBatch' in host_v55 and 'sendBatch' in host_v55)
    ok('v5.4 대기 시간 단축 상수', 'FINAL_GRACE_MS = 550' in host_v55 and 'HELD_GRACE_MS = 550' in host_v55)
    ok('인식기 재생성 복구', 'rebuildRecognition' in host_v55 and 'restartFails' in host_v55)
    ok('재시작 상태 점 CSS', '.pulse.conn' in host_v55 and "setState('conn'" in host_v55)
    ok('pump 예외에도 풀림(try/finally)', 'finally {' in host_v55 and 'pumping = false' in host_v55)

    # ---- host.html / host-ai.html (v7 AI 음성인식+번역, 2026-12-20부터 host.html 이 기본) ----
    host_now = (ROOT / 'host.html').read_text(encoding='utf-8')
    ai_path = ROOT / 'host-ai.html'
    ok('host-ai.html 존재', ai_path.exists())
    ai_cur = ai_path.read_text(encoding='utf-8') if ai_path.exists() else ''
    ok('host.html = AI 음성인식+번역 기본 화면(host-ai.html 과 동일)', host_now == ai_cur and "HOST_VERSION = 'AI v2.2'" in host_now)
    for label, ai in [('host.html', host_now), ('host-ai.html', ai_cur)]:
        ok(label + ' AI 화면 헤더 배지 "AI 음성인식+번역"', 'AI 음성인식+번역' in ai and 'id="aiBadge"' in ai)
        ok(label + ' AI 화면 교회 로고', 'assets/kyspc-logo.png' in ai)
        ok(label + ' AI 화면 성도 참여 QR·방 이름·방 비우기', 'id="qrbox"' in ai and 'id="roomInput"' in ai and 'id="clearBtn"' in ai)
        ok(label + ' AI 화면 오늘 설교 용어 패널', 'id="glossPanel"' in ai and 'id="glossInput"' in ai and 'id="glossCount"' in ai and '딤낫 세라=Timnath-serah' in ai)
        ok(label + ' AI 화면 한↔영 전환', 'data-mode="ko2en"' in ai and 'data-mode="en2ko"' in ai)
        ok(label + ' AI 화면 직접 입력', 'id="manualIn"' in ai and 'id="sendBtn"' in ai)
        ok(label + ' AI 화면 마이크 레벨 바·상태 표시', 'id="levelFill"' in ai and 'id="vadState"' in ai and '말씀 감지 중' in ai and '조용함 · 대기 중' in ai)
        m3 = re.search(r'<select id="speedSel">(.*?)</select>', ai, re.S)
        ai_opts = re.findall(r'<option value="([^"]+)"[^>]*>([^<]+)</option>', m3.group(1)) if m3 else []
        ok(label + ' AI 화면 쉼 시간 3단계(fast/normal/slow)', [o[0] for o in ai_opts] == ['fast', 'normal', 'slow'], repr(ai_opts))
        ai_labels = ' | '.join(o[1] for o in ai_opts)
        ok(label + ' AI 화면 쉼 시간 0.5/0.8/1.2초', '0.5초' in ai_labels and '0.8초' in ai_labels and '1.2초' in ai_labels, ai_labels)
        ok(label + ' AI 화면 크롬 SpeechRecognition 미사용', 'webkitSpeechRecognition' not in ai and 'new SR' not in ai and 'SpeechRecognition' not in ai)
        ok(label + ' AI 화면 MediaRecorder + getUserMedia 옵션', 'new MediaRecorder' in ai and 'navigator.mediaDevices.getUserMedia' in ai and
           'echoCancellation: false' in ai and 'noiseSuppression: true' in ai and 'autoGainControl: false' in ai)
        ok(label + ' AI 화면 AudioContext/AnalyserNode', 'createMediaStreamSource' in ai and 'createAnalyser' in ai and 'getFloatTimeDomainData' in ai)
        ok(label + ' AI 화면 transcribe_and_translate 전송', "action: 'transcribe_and_translate'" in ai and 'audioBase64' in ai and 'prevContext' in ai)
        ok(label + ' AI 화면 직접 입력은 translate 액션', "action: 'translate'" in ai and 'buildManualPayload' in ai)
        ok(label + ' AI 화면 VAD 분할(쉼·최대 3초)', 'createVadSegmenter' in ai and 'VAD_MAX_SEGMENT_MS = 3000' in ai and "reason: 'max'" in ai)
        ok(label + ' AI 화면 동시 2건 전송 큐(clientSeq 순서 보장)', 'sendQueue' in ai and 'pumpSend' in ai and 'MAX_INFLIGHT = 2' in ai and 'clientSeq' in ai and 'deliver(item)' in ai)
        ok(label + ' AI 화면 버전 표기', "HOST_VERSION = 'AI v2.2'" in ai and 'id="verBadge"' in ai)
        ok(label + ' 원격 리모컨 폴링(2.5초·remote_state·role=host)', 'REMOTE_POLL_MS = 2500' in ai and 'api=remote_state' in ai and 'role=host' in ai and 'applyRemoteState' in ai)
        ok(label + ' 원격 3단계(on/pause/off) 배지·배너', 'remoteMode' in ai and 'pauseByRemote' in ai and "remoteChip" in ai and 'remoteBanner' in ai and '일시정지됨 (Pause)' in ai and '통역 꺼짐 (OFF)' in ai)
        ok(label + ' 원격 OFF 즉시 중지(전송 버리고 stopRecorder)', 'stopRecorder(!!discardPending)' in ai and 'sendQueue.length = 0' in ai and 'wasRemotePaused' in ai)
        ok(label + ' 폰 방송 시작: 첫 폴링은 updatedAt 기준선만 · 새 updatedAt 만 startAi(true)',
           'lastRemoteUpdatedAt = null' in ai and 'freshRemoteOn' in ai and 'startAi(true)' in ai and 'upd > lastRemoteUpdatedAt' in ai)
        m_enter = re.search(r'async function enterApp\(\) \{(.*?)\n\}', ai, re.S)
        ok(label + ' 잠금 해제(enterApp)에서 바로 원격 폴링 시작', bool(m_enter) and 'startRemotePolling();' in m_enter.group(1))
        ok(label + ' 폰 방송 시작 실패 안내 · 중복 시작 방지(startBusy)',
           'startBusy' in ai and '폰에서 방송 시작(ON)을 눌렀지만 시작하지 못했습니다' in ai and '그 뒤 폰에서 ▶️ 방송 시작(ON)을 한 번 더 눌러 주세요' in ai)
        ok(label + ' 폰 방송 시작 실패 시 대기 문구 안내', '폰에서 ▶️ 방송 시작(ON)을 다시 누르거나' in ai)
        ok(label + ' 안내 문구가 기본 host.html 을 가리킴', '기본 주소 <code>host.html</code>' in ai and '실험 버전(host-ai.html)' not in ai)

    # ---- remote.html (폰 원격 ON / PAUSE / OFF 리모컨) ----
    rpath = ROOT / 'remote.html'
    ok('remote.html 존재', rpath.exists())
    rem = rpath.read_text(encoding='utf-8') if rpath.exists() else ''
    ok('리모컨 교회 로고·아이콘·manifest', 'assets/kyspc-logo.png' in rem and 'assets/icons/icon-192.png' in rem and 'manifest.webmanifest' in rem)
    ok('리모컨 3단계 버튼(on/pause/off)', rem.count('data-mode="on"') >= 1 and rem.count('data-mode="pause"') >= 1 and rem.count('data-mode="off"') >= 1)
    ok('리모컨 버튼 문구', '통역 켜기 / 재개 (ON)' in rem and '일시정지 (Pause)' in rem and '통역 끄기 (OFF)' in rem)
    ok('리모컨 PIN 잠금·저장', 'id="pinInput"' in rem and 'kh_remote_pin' in rem and "action: 'verify'" in rem)
    ok('리모컨 set_remote_state mode 전송', "action: 'set_remote_state'" in rem and 'mode: mode' in rem)
    ok('리모컨 remote_state 3초 폴링', 'POLL_MS = 3000' in rem and 'api=remote_state' in rem)
    ok('리모컨 방 선택 main · ?room=', "'main'" in rem and "search).get('room')" in rem)
    ok('리모컨 방송실 PC 연결 판정 12초', 'HOST_STALE_MS = 12000' in rem and '방송실 PC 연결됨' in rem and '방송실 PC 대기/꺼짐' in rem)
    ok('리모컨 3단계 상태 문구', '통역 켜짐 (ON)' in rem and '일시정지 (Pause)' in rem and '통역 꺼짐 (OFF)' in rem)
    ok('리모컨이 /exec 주소와 같은 백엔드 사용', 'AKfycbwdJl2iOykcH8dQ_9s4IGhTK5fs4AaRTd8uwjLfhlI2wfwEI7cjvhr7mXuZlX7dM_IkKA' in rem)
    ok('리모컨 성도 화면 링크·복사', 'index.html?room=' in rem and 'copyLinkBtn' in rem)
    ok('리모컨에 OpenAI 키 없음', 'OPENAI_API_KEY' not in rem and 'sk-' not in rem)
    ok('리모컨 안내: ON을 누르면 열린 방송실 PC에서 바로 시작됩니다', 'ON을 누르면 열린 방송실 PC에서 바로 시작됩니다.' in rem)
    ok('리모컨 ON 버튼: mode on + 방송실 PC 대기 중이면 방송 시작으로 열림',
       'buttonStateFor' in rem and '방송 시작' in rem and 'hostActive' in rem and 'hostOnline' in rem)
    ok('리모컨 방송 시작 직후 시작 중… 잠금', 'startPendingUntil' in rem and '시작 중…' in rem)

    idx = (ROOT / 'index.html').read_text(encoding='utf-8')
    ok('성도 화면 실패 백오프', 'failCount > 0' in idx and 'idleMs < 15000) return 600' in idx)
    ok('성도 화면 속도 배지', 'id="rateBadge"' in idx)
    ok('성도 화면 − / + 버튼', 'id="rateDown"' in idx and 'id="rateUp"' in idx)
    m2 = re.search(r'<input type="range" id="rateRange"([^>]*)>', idx)
    attrs = m2.group(1) if m2 else ''
    ok('슬라이더 0.7~1.6 · 0.1 단위',
       'min="0.7"' in attrs and 'max="1.6"' in attrs and 'step="0.1"' in attrs, attrs.strip())
    quick = re.findall(r'data-rate="([^"]+)"', idx)
    ok('빠른 선택 0.8/1.0/1.2/1.4', quick == ['0.8', '1.0', '1.2', '1.4'], repr(quick))
    ok('옛 속도 select 제거', 'id="rateSel"' not in idx)

    print('\n'.join(out))
    return 'FAIL' not in '\n'.join(out)


# ---------------------------------------------------------------------------
# 비동기 pump() 검증: 모든 테스트가 '빠르게 말하면서 큐가 밀리는' 상황을 가상 서버로 재현한다.
# ---------------------------------------------------------------------------
ASYNC_STUB = r"""
function FakeSR(){ this.lang=''; this.continuous=false; this.interimResults=false; this.maxAlternatives=1; }
FakeSR.prototype.start = function(){ if (this.onstart) this.onstart(); };
FakeSR.prototype.stop  = function(){ if (this.onend) this.onend(); };
FakeSR.prototype.abort = function(){ if (this.onend) this.onend(); };
const window = { SpeechRecognition: FakeSR, addEventListener(){}, };
globalThis.AbortController = function(){ this.signal = {}; this.abort = function(){}; };

globalThis.__calls = [];
globalThis.__gates = [];
globalThis.__timers = [];
globalThis.__tid = 0;
globalThis.__failLeft = 0;
globalThis.__seq = 1;
globalThis.__batchFailIndex = -1;
globalThis.setTimeout = function(fn, ms){ const id = ++__tid; __timers.push({ id: id, fn: fn }); return id; };
globalThis.clearTimeout = function(id){ for (let k = 0; k < __timers.length; k++) if (__timers[k].id === id) { __timers.splice(k, 1); break; } };
globalThis.setInterval = function(){ return 0; };
globalThis.clearInterval = function(){};
globalThis.__runOneTimer = function(){
  if (!__timers.length) return false;
  const t = __timers.shift(); t.fn(); return true;
};
// 가상 서버: 요청은 __release 가 게이트를 열 때까지 '진행 중' 으로 머문다.
// items 배열이 오면 서버가 항목별로 개별 결과(results)를 돌려주는 배치 응답을 흉내 낸다.
globalThis.fetch = async function(url, opt){
  const body = JSON.parse(opt.body);
  __calls.push(body);
  await new Promise(function(res){ __gates.push(res); });
  if (__failLeft > 0) { __failLeft--; throw new Error('network'); }
  if (body.items && body.items.length) {
    return { json: async function(){ return { ok: true, room: 'main', count: body.items.length,
      results: body.items.map(function(it, idx){
        if (idx === __batchFailIndex) return { ok: false, error: 'empty_translation', src: it.src, tgt: it.tgt, text: it.text };
        return { ok: true, seq: __seq++, src: it.src, tgt: it.tgt, ko: it.text, en: 'EN ' + it.text, engine: 'openai' };
      }) }; } };
  }
  return { json: async function(){ return { ok: true, seq: __seq++, src: body.src, tgt: body.tgt,
    ko: body.text, en: 'EN ' + body.text, engine: 'openai' }; } };
};
globalThis.__release = function(n){
  n = n || 1;
  for (let k = 0; k < n; k++) { const r = __gates.shift(); if (r) r(); }
};
"""

ASYNC_TEST = r"""
const __results = [];
function ok(name, cond, extra){ __results.push((cond ? 'PASS' : 'FAIL') + '  ' + name + (extra ? '  ' + extra : '')); }
const __steps = [];
globalThis.__steps = __steps;
const T = function(text){ return { action: 'translate', text: text, src: 'ko', tgt: 'en' }; };

// 1) 첫 문장은 단건(대기 0), 처리 중 쌓인 문장들은 합치지 않고 items 배열 하나로 병렬 요청
__steps.push(function(){ logBox.children.length = 0; logBox.firstChild = null; enqueue(T('첫 번째로 긴 문장이 여기에 들어옵니다')); });
__steps.push(function(){
  enqueue(T('감사합니다'));
  enqueue(T('아멘'));
  enqueue(T('두 번째 문장은 보통 길이의 문장입니다'));
});
__steps.push(function(){
  ok('첫 요청은 첫 문장(단건, 대기 0)', __calls.length === 1 && __calls[0].text === '첫 번째로 긴 문장이 여기에 들어옵니다' && !__calls[0].items);
  __release(1);
});
__steps.push(function(){
  const c = __calls[1] || {};
  ok('밀린 3문장은 한 번의 POST(items 3개)로 묶음', __calls.length === 2 && Array.isArray(c.items) && c.items.length === 3,
     JSON.stringify(__calls.map(function(x){ return x.items ? x.items.length : x.text; })));
  ok('문장은 합치지 않고 각각 따로', !!c.items && c.items[0].text === '감사합니다' && c.items[1].text === '아멘' && c.items[2].text === '두 번째 문장은 보통 길이의 문장입니다');
  ok('배치 items 에 항목별 방향', !!c.items && c.items.every(function(it){ return it.src === 'ko' && it.tgt === 'en'; }));
  __release(1);
});
__steps.push(function(){
  const texts = logBox.children.map(function(x){ return x.children[0].textContent; });
  ok('배치 결과 3건이 개별 말풍선으로 로그에 남음(최신이 위)', texts.length === 4 && texts[0].indexOf('두 번째 문장은 보통') >= 0 && texts[1].indexOf('아멘') >= 0 && texts[2].indexOf('감사합니다') >= 0,
     JSON.stringify(texts));
  ok('4건 모두 sent 증가', sent === 4, 'sent=' + sent);
  ok('모두 처리 후 pumping=false, queue 비었음', pumping === false && queue.length === 0);
});

// 2) 요청 실패(네트워크·타임아웃)가 나도 pump 가 멈추지 않는다
__steps.push(function(){
  __calls.length = 0; __failLeft = 2;
  __sentBefore = sent;
  enqueue(T('실패할 첫 조각입니다 여러분'));
  enqueue(T('성공할 두 번째 조각입니다'));
});
__steps.push(function(){
  ok('첫 조각 요청됨(대기)', __calls.length === 1 && __calls[0].text === '실패할 첫 조각입니다 여러분');
  __release(1);
});
__steps.push(function(){
  ok('1차 실패 뒤 재시도 요청됨', __calls.length === 2, JSON.stringify(__calls.map(function(c){ return c.text; })));
  __release(1);
});
__steps.push(function(){
  ok('두 번째 조각도 요청됨(멈추지 않음)', __calls.length === 3 && __calls[2].text === '성공할 두 번째 조각입니다', JSON.stringify(__calls.map(function(c){ return c.text; })));
  ok('실패 카운트 1', failed === __failBefore + 1, 'failed=' + failed);
  __release(1);
});
__steps.push(function(){
  ok('성공 카운트 증가 / pumping=false / queue 비었음', sent === __sentBefore + 1 && pumping === false && queue.length === 0, 'sent=' + sent);
});

// 3) 기록 함수(addLogResult)가 예외를 던져도 pump 는 계속 돈다
__steps.push(function(){
  const orig = addLogResult; let boomOnce = true;
  addLogResult = function(item, res){ if (boomOnce) { boomOnce = false; throw new Error('log boom'); } return orig(item, res); };
  __calls.length = 0; __failLeft = 0;
  enqueue(T('첫 번째 로그에서 예외가 나는 문장'));
});
__steps.push(function(){
  enqueue(T('그래도 처리되는 두 번째 문장'));
  __release(1);
});
__steps.push(function(){
  ok('로그 예외 뒤에도 다음 조각 요청됨', __calls.length === 2, 'calls=' + __calls.length);
  __release(1);
});
__steps.push(function(){
  ok('로그 예외 뒤 큐가 이어서 처리됨', __calls.length === 2 && queue.length === 0, 'calls=' + __calls.length + ' q=' + queue.length);
});

// 4) 큐 꺼내기가 한 번 예외를 던져도 finally 로 pump 가 살아난다 (타이머 재진입)
globalThis.__t4 = {};
__steps.push(function(){
  const orig = takeNextItem; let once = true;
  takeNextItem = function(){ if (once) { once = false; throw new Error('take boom'); } return orig(); };
  __calls.length = 0;
  enqueue(T('예외 뒤 다시 집어 가는 문장'));
  __t4.pumpingAfterThrow = pumping;
  __t4.timerAfterThrow = __timers.length;
});
__steps.push(function(){
  ok('예외 직후 pumping=false 로 풀림', __t4.pumpingAfterThrow === false);
  ok('타이머 재진입 예약됨', __t4.timerAfterThrow > 0, 'timers=' + __t4.timerAfterThrow);
});
__steps.push(function(){
  ok('타이머 재진입 뒤 문장이 처리됨', __calls.length === 1 && queue.length === 0, 'calls=' + __calls.length + ' q=' + queue.length);
  __release(1);
});
__steps.push(function(){
  ok('예외 복구 뒤 pumping=false', pumping === false);
});

// 5) 5건이 밀리면 최대 4건은 배치(병렬), 나머지 1건은 다음 단건으로. 배치 안 한 항목 실패만 실패 처리
__steps.push(function(){
  __calls.length = 0; __failLeft = 0; __seq = 100; __batchFailIndex = 1;
  globalThis.__sent5 = sent; globalThis.__fail5 = failed;
  logBox.children.length = 0; logBox.firstChild = null;
  enqueue(T('배치 앞 첫 문장입니다'));
});
__steps.push(function(){
  for (let k = 2; k <= 6; k++) enqueue(T('밀린 문장 ' + k + '번째입니다'));
});
__steps.push(function(){
  ok('첫 요청은 단건', __calls.length === 1 && __calls[0].text === '배치 앞 첫 문장입니다');
  __release(1);
});
__steps.push(function(){
  const c = __calls[1] || {};
  ok('큐 5건 중 4건만 배치', __calls.length === 2 && !!c.items && c.items.length === 4, JSON.stringify(__calls.map(function(x){ return x.items ? x.items.length : x.text; })).slice(0, 200));
  ok('배치 순서 유지(2~5번째)', !!c.items && c.items[0].text === '밀린 문장 2번째입니다' && c.items[3].text === '밀린 문장 5번째입니다');
  __release(1);
});
__steps.push(function(){
  const texts = logBox.children.map(function(x){ return x.children[0].textContent; });
  ok('배치 4건 중 성공 3건 + 실패 1건만 실패 처리', sent === __sent5 + 4 && failed === __fail5 + 1, 'sent=' + sent + ' failed=' + failed);
  ok('배치 실패 항목은 실패로 표시', (function(){
    const f = logBox.children.filter(function(x){ return x.children[1].textContent.indexOf('(번역 실패)') >= 0; });
    return f.length === 1 && f[0].children[0].textContent.indexOf('밀린 문장 3번째입니다') >= 0;
  })(), JSON.stringify(texts));
  ok('배치 성공 항목은 개별 줄(3건)', logBox.children.filter(function(x){ return x.children[0].textContent.indexOf('밀린 문장') >= 0 && x.children[1].textContent.indexOf('(번역 실패)') < 0; }).length === 3, JSON.stringify(texts));
  const c = __calls[2] || {};
  ok('남은 1건은 다음 단건 요청', __calls.length === 3 && c.text === '밀린 문장 6번째입니다' && !c.items, JSON.stringify(__calls.map(function(x){ return x.items ? x.items.length : x.text; })));
  __release(1);
});
__steps.push(function(){
  ok('나머지 1건까지 처리 후 sent +5 / failed +1', sent === __sent5 + 5 && failed === __fail5 + 1 && queue.length === 0 && pumping === false, 'sent=' + sent + ' failed=' + failed);
  __batchFailIndex = -1;
});

globalThis.__failBefore = failed;
globalThis.__sentBefore = 0;
globalThis.__done = false;
globalThis.__idx = 0;
globalThis.__step = function(){
  if (__idx >= __steps.length) { globalThis.__done = true; return false; }
  __steps[__idx++]();
  return true;
};
"""


AI_PRELUDE = r"""
const window = { addEventListener(){}, AudioContext: null };
globalThis.__modeBtns = [];
(function(){
  const b0 = mkEl('m0', 'button'); b0.dataset.mode = 'ko2en';
  const b1 = mkEl('m1', 'button'); b1.dataset.mode = 'en2ko';
  __modeBtns.push(b0, b1);
})();
"""

AI_TEST = r"""
const __out = [];
function ok(name, cond, extra){ __out.push((cond ? 'PASS' : 'FAIL') + '  ' + name + (extra ? '  ' + extra : '')); }
function eq(name, a, b){ ok(name, JSON.stringify(a) === JSON.stringify(b), 'got=' + JSON.stringify(a) + ' want=' + JSON.stringify(b)); }

// --- 1. 기본 모드·쉼 시간 ---
eq('AI 기본 방향 src', MODE().src, 'ko'); eq('AI 기본 방향 tgt', MODE().tgt, 'en');
eq('AI 기본 쉼 시간 보통 800ms', aiSpeedCfg().pauseMs, 800);
eq('빠름 500ms', AI_SPEEDS.fast.pauseMs, 500); eq('보통 800ms', AI_SPEEDS.normal.pauseMs, 800); eq('여유 1200ms', AI_SPEEDS.slow.pauseMs, 1200);
eq('최대 길이 3.5초', AI_SPEEDS.normal.maxMs, 3500); eq('빠름 최대 3초', AI_SPEEDS.fast.maxMs, 3000); eq('여유 최대 4.5초', AI_SPEEDS.slow.maxMs, 4500);
eq('쉼 선택지 표시', speedChip.textContent, '보통');

// --- 2. VAD: 무음은 시작하지 않는다 ---
const seg = createVadSegmenter({ pauseMs: 800, maxMs: 5000, speechRms: 0.02 });
let r = seg.tick(0.001, 1000);
ok('조용함 → 시작 안 함', r.start === false && !seg.isActive());
r = seg.tick(0.01, 1050);
ok('기준 미만 소리 → 시작 안 함', !r.start && !seg.isActive());
r = seg.tick(0.05, 1100);
ok('말소리 감지 → 녹음 구간 시작', r.start === true && seg.isActive());
for (let t = 1150; t <= 1900; t += 50) r = seg.tick(0.05, t);
ok('말하는 중에는 stop 없음', r.stop === false && seg.isActive());
r = seg.tick(0.001, 2400);
ok('쉼 800ms 전에는 stop 없음', r.stop === false && seg.isActive());
r = seg.tick(0.001, 2700);
ok('쉼 800ms 도달 → pause 로 종료·전송', r.stop === true && r.reason === 'pause' && r.send === true && !seg.isActive(), JSON.stringify(r));

// --- 3. VAD: 연속 발화 최대 5초에서 끊는다 ---
const seg2 = createVadSegmenter({ pauseMs: 800, maxMs: 5000, speechRms: 0.02 });
let r2 = seg2.tick(0.05, 10000);
for (let t = 10050; t < 15000; t += 50) r2 = seg2.tick(0.05, t);
ok('5초 전에는 stop 없음', !r2.stop && seg2.isActive());
r2 = seg2.tick(0.05, 15000);
ok('연속 발화 5초 → max 로 종료·전송', r2.stop === true && r2.reason === 'max' && r2.send === true, JSON.stringify(r2));
seg2.begin(15000);
ok('최대 길이 후 새 구간 시작 가능', seg2.isActive());
r2 = seg2.tick(0.05, 15050);
ok('새 구간에서도 말소리 유지', r2.stop === false && seg2.isActive());

// --- 4. 짧은 잡음(120ms 미만)은 보내지 않는다 ---
const seg3 = createVadSegmenter({ pauseMs: 800, maxMs: 5000, speechRms: 0.02, minVoicedMs: 120 });
let r3 = seg3.tick(0.05, 20000);
ok('짧은 잡음 시작', r3.start === true);
r3 = seg3.tick(0.001, 20800);
ok('짧은 잡음은 send=false 로 버림', r3.stop === true && r3.reason === 'pause' && r3.send === false, JSON.stringify(r3));

// --- 5. 레벨 계산 ---
eq('computeRms(float) 무음', computeRms([0, 0, 0, 0]), 0);
ok('computeRms(float) 값', Math.abs(computeRms([0.5, -0.5, 0.5, -0.5]) - 0.5) < 1e-9);

// --- 6. 문맥(prevContext) 최근 2문장 ---
pushRecent('첫 문장입니다', 'First sentence.');
pushRecent('둘째 문장입니다', 'Second sentence.');
pushRecent('셋째 문장입니다', 'Third sentence.');
const pc = prevContextPayload();
ok('prevContext 최근 2문장만', pc.length === 2 && pc[0].srcText === '둘째 문장입니다' && pc[1].srcText === '셋째 문장입니다' && pc[1].tgtText === 'Third sentence.', JSON.stringify(pc));

// --- 7. 전사·번역 요청 본문 ---
glossInput.value = '딤낫 세라=Timnath-serah\n길갈=Gilgal';
refreshGlossaryUi();
eq('용어 2개 적용 표시', glossCount.textContent, '2개 적용 중');
const stp = buildSttPayload('QUJDRA==', 'audio/webm', 'ko', 'en');
eq('STT action', stp.action, 'transcribe_and_translate');
eq('STT 오디오 base64', stp.audioBase64, 'QUJDRA==');
eq('STT mimeType·filename', [stp.mimeType, stp.filename], ['audio/webm', 'speech.webm']);
eq('STT 방향', [stp.src, stp.tgt], ['ko', 'en']);
ok('STT prevContext 첨부', Array.isArray(stp.prevContext) && stp.prevContext.length === 2);
ok('STT 용어 첨부', Array.isArray(stp.glossary) && stp.glossary.length === 2 && stp.glossary[0].ko === '딤낫 세라');
eq('ogg 파일명', buildSttPayload('AA==', 'audio/ogg;codecs=opus', 'ko', 'en').filename, 'speech.ogg');

// --- 8. 직접 입력은 기존 translate 액션 ---
const mp = buildManualPayload('오늘은 여호수아 1장 말씀입니다.');
eq('수동 입력 action', mp.action, 'translate');
eq('수동 입력 방향', [mp.src, mp.tgt], ['ko', 'en']);
ok('수동 입력에도 용어 첨부', Array.isArray(mp.glossary) && mp.glossary.length === 2);
const parts = splitManualText('첫 번째 문장입니다. 두 번째 문장은 조금 더 길게 이어집니다. ' + '가나다라마바사아자차카타파하 '.repeat(6));
ok('긴 수동 입력 분할', parts.length >= 2 && parts.every(function(x){ return x.length <= 64; }), JSON.stringify(parts.map(function(x){ return x.length; })));

// --- 9. 영→한 전환 ---
setMode('en2ko');
eq('전환 후 방향', [MODE().src, MODE().tgt], ['en', 'ko']);
eq('전환 후 버튼', __modeBtns[1].classList.contains('on'), true);
eq('전환 시 문맥 초기화', prevContextPayload().length, 0);
eq('영→한 수동 입력 문구', manualIn.placeholder, '영어 직접 입력 (announcements, prayer, etc.)');
const mp2 = buildManualPayload('The Lord is our shepherd.');
eq('영→한 수동 입력 방향', [mp2.src, mp2.tgt], ['en', 'ko']);
ok('영→한에는 용어 미첨부', !mp2.glossary);
setMode('ko2en');

__out.join('\n');
"""


def run_host_ai():
    """host.html(기본) · host-ai.html 의 VAD 구간 감지·payload·문맥을 quickjs 로 검증."""
    all_ok = True
    for name in ('host.html', 'host-ai.html'):
        src = script_of(ROOT / name, 'KYSPC 실시간 통역 · 방송실 화면 (host) — AI 음성인식+번역')
        ctx = quickjs.Context()
        try:
            ctx.eval(PRELUDE + AI_PRELUDE + src + AI_TEST)
        except quickjs.JSException as e:
            print('JS ERROR (' + name + '):', e)
            return False
        result = str(ctx.eval('__out.join("\\n")'))
        print('[' + name + ']')
        print(result)
        all_ok = all_ok and ('FAIL' not in result) and ('PASS' in result)
    return all_ok


def run_async():
    """pump() 의 비동기 동작(병합 없음·실패 후 계속·예외에도 안 멈춤)을 quickjs 로 검증."""
    src = script_of(ROOT / 'host-v55.html', 'KYSPC 실시간 통역 · 방송실 화면 (host)')
    ctx = quickjs.Context()
    try:
        ctx.eval(PRELUDE + ASYNC_STUB + src + ASYNC_TEST)
    except quickjs.JSException as e:
        print('JS ERROR (async):', e)
        return False
    guard = 0
    while guard < 800:
        guard += 1
        while True:
            if not ctx.execute_pending_job():
                break
        if ctx.eval('__timers.length') > 0:
            ctx.eval('__runOneTimer()')
            continue
        if ctx.eval('!!__done'):
            break
        if ctx.eval('__idx < __steps.length'):
            ctx.eval('__step()')
            continue
        break
    res = str(ctx.eval('__results.join("\\n")'))
    print(res)
    return 'FAIL' not in res and 'PASS' in res


if __name__ == '__main__':
    print('==== host-v55.html (이전 v5.5) ====')
    a = run_host()
    print('\n==== index.html ====')
    b = run_listener()
    print('\n==== HTML 컨트롤 ====')
    c = run_static()
    print('\n==== pump 비동기 ====')
    d = run_async()
    print('\n==== host.html / host-ai.html (AI 음성인식+번역) ====')
    e = run_host_ai()
    print('\nRESULT:', 'ALL PASS' if (a and b and c and d and e) else 'FAILURES PRESENT')
    sys.exit(0 if (a and b and c and d and e) else 1)
