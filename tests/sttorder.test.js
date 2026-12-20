#!/usr/bin/env node
/* eslint-disable no-console */
/**
 * v8 STT(transcribe_and_translate) clientSeq 도착 순서 보장 테스트 (Node.js)
 *
 * 방송실 화면이 두 건을 동시에 보내 응답 순서가 뒤바뀌어도, 서버가 clientSeq 순서대로
 * 방(lines)에 저장하는지 검사한다: 보관(held)→앞 번호 도착 시 이어서 저장, 오래 걸린
 * 항목의 흘려보내기, 재시도 중복, 새로고침으로 번호가 1부터 다시 시작하는 경우.
 */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

function findCodeGs() {
  if (process.argv[2]) return process.argv[2];
  const candidates = [
    path.join(__dirname, '..', '..', 'kyspc-interpret-backend', 'Code.gs'),
    path.join(__dirname, '..', 'Code.gs'),
  ];
  for (const p of candidates) if (fs.existsSync(p)) return p;
  throw new Error('Code.gs not found');
}

const AUDIO_B64 = Buffer.from('FAKE-WEBM-AUDIO-BYTES').toString('base64');
const cache = new Map();
let sttQueue = [];
const sandbox = {
  PropertiesService: { getScriptProperties: () => ({ getProperty: (k) => (k === 'OPENAI_API_KEY' ? 'sk-test' : k === 'HOST_PIN' ? '15015' : null) }) },
  CacheService: { getScriptCache: () => ({ get: (k) => (cache.has(k) ? cache.get(k) : null), put: (k, v) => cache.set(k, v), remove: (k) => cache.delete(k) }) },
  LockService: { getScriptLock: () => ({ tryLock: () => true, releaseLock: () => {} }) },
  ContentService: { createTextOutput: (t) => ({ content: t, setMimeType() { return this; } }), MimeType: { JSON: 'json' } },
  Utilities: {
    base64Decode: (s) => Buffer.from(String(s || ''), 'base64'),
    newBlob: (bytes, mime, name) => ({ bytes, mime, name }),
  },
  LanguageApp: { translate: (t) => t },
  UrlFetchApp: {
    fetch: (url) => {
      if (String(url).indexOf('/audio/transcriptions') >= 0) {
        const text = sttQueue.length ? sttQueue.shift() : '기본 문장';
        return { getResponseCode: () => 200, getContentText: () => JSON.stringify({ text: text }) };
      }
      return { getResponseCode: () => 200, getContentText: () => JSON.stringify({ choices: [{ message: { content: 'EN:' + lastTranslatedText } }] }) };
    },
  },
  Logger: { log() {} },
};
let lastTranslatedText = '';
vm.createContext(sandbox);
vm.runInContext(fs.readFileSync(findCodeGs(), 'utf8'), sandbox);

function post(body) {
  return JSON.parse(sandbox.doPost({ postData: { contents: JSON.stringify(body) } }).content);
}
function poll() {
  return JSON.parse(sandbox.doGet({ parameter: { api: 'poll', room: 'ordertest', since: '0' } }).content);
}
function stt(cs, text, boot) {
  sttQueue.push(text);
  lastTranslatedText = text;
  const body = {
    action: 'transcribe_and_translate', pin: '15015', room: 'ordertest',
    audioBase64: AUDIO_B64, mimeType: 'audio/webm', filename: 'speech.webm',
    src: 'ko', tgt: 'en', clientSeq: cs,
  };
  if (boot) body.clientBoot = boot;
  return post(body);
}

let passed = 0, failed = 0;
function ok(name, cond, extra) {
  if (cond) { passed++; console.log('PASS  ' + name); }
  else { failed++; console.log('FAIL  ' + name + (extra ? '  ' + extra : '')); }
}

post({ action: 'clear', pin: '15015', room: 'ordertest' });

// 1) 뒤 번호(2)가 먼저 도착 → 보관, 앞 번호(1)가 오면 1, 2 순서대로 저장
let r2 = stt(2, '둘째 문장');
ok('뒤 번호(2) 먼저 도착 → held:true', r2.ok === true && r2.held === true, JSON.stringify(r2));
ok('보관 중에는 방에 저장되지 않음', poll().latestSeq === 0);
let r1 = stt(1, '첫째 문장');
ok('앞 번호(1) 저장 seq 1', r1.ok === true && r1.seq === 1, JSON.stringify(r1));
let p = poll();
ok('1, 2 순서대로 저장됨', p.latestSeq === 2 && p.lines[0].ko === '첫째 문장' && p.lines[1].ko === '둘째 문장', JSON.stringify(p.lines));

// 2) 4가 먼저, 3이 나중 → 3, 4 순서
stt(4, '넷째 문장');
let r3 = stt(3, '셋째 문장');
p = poll();
ok('3, 4 도 순서대로 저장', p.latestSeq === 4 && p.lines[2].ko === '셋째 문장' && p.lines[3].ko === '넷째 문장' && r3.seq === 3, JSON.stringify(p.lines.slice(2)));

// 3) 응답 유실 후 같은 번호 재시도 → 중복 저장 안 함
let dup = stt(4, '넷째 문장');
p = poll();
ok('같은 번호 재시도는 duplicate 로 돌려주고 줄이 늘지 않음', dup.ok === true && dup.duplicate === true && p.latestSeq === 4, JSON.stringify(dup));

// 4) 앞 번호가 실패해 오지 않으면 8초 뒤 순서를 비켜서라도 저장
stt(6, '여섯째 문장');
stt(7, '일곱째 문장');
p = poll();
ok('5가 없으면 6,7 은 잠시 보관', p.latestSeq === 4);
// 보관 시각을 9초 전으로 돌려 다음 요청 때 흘려보내지도록 만든다
const raw = JSON.parse(cache.get('room_ordertest'));
raw.held['6'].at = Date.now() - 9000;
raw.held['7'].at = Date.now() - 9000;
cache.set('room_ordertest', JSON.stringify(raw));
stt(8, '여덟째 문장');
p = poll();
ok('기다린 항목(6,7,8)이 순서대로 흘러나옴', p.latestSeq === 7 && p.lines[4].ko === '여섯째 문장' && p.lines[5].ko === '일곱째 문장' && p.lines[6].ko === '여덟째 문장', JSON.stringify(p.lines.slice(4)));

// 5) 새로고침으로 번호가 1부터 다시 시작 → 새 기준으로 저장
let rs = stt(1, '새로 시작 첫 문장');
p = poll();
ok('번호 재시작(1)도 정상 저장', rs.ok === true && rs.seq === 8 && p.lines[7].ko === '새로 시작 첫 문장', JSON.stringify(rs));
stt(2, '새로 시작 둘째 문장');
p = poll();
ok('이어서 2 도 정상 저장', p.latestSeq === 9 && p.lines[8].ko === '새로 시작 둘째 문장');

// 6) clientSeq 없는 기존 요청은 그대로 저장
sttQueue.push('번호 없는 문장'); lastTranslatedText = '번호 없는 문장';
let rn = post({ action: 'transcribe_and_translate', pin: '15015', room: 'ordertest', audioBase64: AUDIO_B64, mimeType: 'audio/webm', filename: 'speech.webm', src: 'ko', tgt: 'en' });
ok('clientSeq 없는 요청 호환', rn.ok === true && rn.seq === 10, JSON.stringify(rn));

// 7) clientBoot: 같은 화면에서 늦게 도착한 지나간 번호는 저장하지 않는다(순서 어지럽힘 방지)
post({ action: 'clear', pin: '15015', room: 'ordertest' });
stt(1, '부트 첫 문장', 'bootA');
// 3이 먼저 도착해 보관됨 → 2가 안 와서 8초 뒤 stale flush 로 3이 먼저 저장됨
stt(3, '부트 셋째 문장', 'bootA');
let raw2 = JSON.parse(cache.get('room_ordertest'));
raw2.held['3'].at = Date.now() - 9000;
cache.set('room_ordertest', JSON.stringify(raw2));
stt(4, '부트 넷째 문장', 'bootA'); // 4도 보관, 3이 오래 기다려 stale flush → 3,4 저장
p = poll();
ok('stale flush 로 3,4 저장(2는 유실)', p.latestSeq === 3 && p.lines[1].ko === '부트 셋째 문장' && p.lines[2].ko === '부트 넷째 문장', JSON.stringify(p.lines.slice(1)));
let late = stt(2, '부트 둘째 문장', 'bootA'); // 매우 늦게 도착
p = poll();
ok('늦게 도착한 2 는 late 로 돌려주고 뒤에 붙이지 않음', late.ok === true && late.late === true && p.latestSeq === 3 && p.lines.length === 3, JSON.stringify(late));
// 8) 같은 boot 에서 새 번호 5 는 이어서 저장
stt(5, '부트 다섯째 문장', 'bootA');
p = poll();
ok('이어서 5 저장', p.latestSeq === 4 && p.lines[3].ko === '부트 다섯째 문장', JSON.stringify(p.lines.slice(2)));
// 9) 새로고침(clientBoot 변경) → 번호 1부터 다시 시작해도 정상 저장
let nb = stt(1, '새 부트 첫 문장', 'bootB');
p = poll();
ok('새 clientBoot 의 1번이 새 기준으로 저장', nb.ok === true && nb.late !== true && nb.seq === 5 && p.lines[4].ko === '새 부트 첫 문장', JSON.stringify(nb));
let nb2 = stt(2, '새 부트 둘째 문장', 'bootB');
p = poll();
ok('새 부트의 2번도 이어서 저장', nb2.seq === 6 && p.lines[5].ko === '새 부트 둘째 문장', JSON.stringify(nb2));

console.log('\n==============================================');
console.log('RESULT: ' + (failed ? 'FAIL' : 'ALL PASS') + ' (' + passed + ' passed, ' + failed + ' failed)');
process.exit(failed ? 1 : 0);
