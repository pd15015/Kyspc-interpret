#!/usr/bin/env node
/* eslint-disable no-console */
/**
 * v7 AI 음성인식 + 번역 단위 테스트 (Node.js)
 *
 * work/kyspc-interpret-backend/Code.gs 를 Apps Script 전역을 흉내 낸 vm 안에서 불러와
 * transcribe_and_translate 액션(오디오 Blob → /audio/transcriptions → 환각 필터 →
 * 기존 설교 번역 → 방 저장)과 ping/에러 경로를 검사한다.
 *
 * 실행:
 *   node tests/transcribe.test.js [Code.gs 경로]
 */
const fs = require('fs');
const path = require('path');
const vm = require('vm');

function findCodeGs() {
  if (process.argv[2]) return process.argv[2];
  if (process.env.KYSPC_CODE_GS) return process.env.KYSPC_CODE_GS;
  const candidates = [
    path.join(__dirname, '..', '..', 'kyspc-interpret-backend', 'Code.gs'),
    path.join(__dirname, '..', 'Code.gs'),
  ];
  for (const p of candidates) if (fs.existsSync(p)) return p;
  throw new Error('Code.gs not found. Pass the path as argv[2].');
}

const TEST_KEY = 'sk-test-DO-NOT-LEAK-1234567890';
const AUDIO_B64 = Buffer.from('FAKE-WEBM-AUDIO-BYTES').toString('base64');

function makeSandbox(opts) {
  opts = opts || {};
  const props = Object.assign({ HOST_PIN: '15015' }, opts.props === undefined ? { OPENAI_API_KEY: TEST_KEY } : opts.props);
  const cache = opts.cache || new Map();
  const calls = { fetch: [], translate: [], logs: [], blobs: [] };
  let fetchHandler = opts.fetch || ((url, params) => {
    if (String(url).indexOf('/audio/transcriptions') >= 0) {
      return { code: 200, body: { text: '오늘은 여호수아 1장 말씀입니다.' } };
    }
    return { code: 200, body: { choices: [{ message: { content: 'Today we read Joshua chapter 1.' } }] } };
  });
  let translateHandler = opts.translate || ((text) => text);

  const sandbox = {
    PropertiesService: {
      getScriptProperties: () => ({
        getProperty: (k) => (Object.prototype.hasOwnProperty.call(props, k) ? props[k] : null),
        setProperty: (k, v) => { props[k] = String(v); },
      }),
    },
    CacheService: {
      getScriptCache: () => ({
        get: (k) => (cache.has(k) ? cache.get(k) : null),
        put: (k, v) => { cache.set(k, v); },
        remove: (k) => { cache.delete(k); },
      }),
    },
    LockService: { getScriptLock: () => ({ tryLock: () => true, releaseLock: () => {} }) },
    ContentService: {
      createTextOutput: (t) => ({ content: t, mimeType: '', setMimeType(m) { this.mimeType = m; return this; } }),
      MimeType: { JSON: 'json' },
    },
    Utilities: {
      base64Decode: (s) => Buffer.from(String(s || ''), 'base64'),
      newBlob: (bytes, mime, name) => {
        const b = { bytes: bytes, mime: mime, name: name,
          getBytes: () => bytes, getContentType: () => mime, getName: () => name };
        calls.blobs.push(b);
        return b;
      },
    },
    LanguageApp: {
      translate: (text, src, tgt) => {
        calls.translate.push({ text, src, tgt });
        return translateHandler(text, src, tgt);
      },
    },
    UrlFetchApp: {
      fetch: (url, params) => {
        calls.fetch.push({ url, params });
        const r = fetchHandler(url, params);
        if (r instanceof Error) throw r;
        return {
          getResponseCode: () => r.code,
          getContentText: () => (typeof r.body === 'string' ? r.body : JSON.stringify(r.body)),
        };
      },
      fetchAll: (requests) => requests.map((req) => {
        calls.fetch.push({ url: req.url, params: req });
        const r = fetchHandler(req.url, req);
        if (r instanceof Error) throw r;
        return {
          getResponseCode: () => r.code,
          getContentText: () => (typeof r.body === 'string' ? r.body : JSON.stringify(r.body)),
        };
      }),
    },
    Logger: { log: (...a) => { calls.logs.push(a.map(String).join(' ')); } },
  };
  vm.createContext(sandbox);
  vm.runInContext(fs.readFileSync(findCodeGs(), 'utf8'), sandbox, { filename: findCodeGs() });
  sandbox.__calls = calls;
  sandbox.__cache = cache;
  sandbox.__props = props;
  sandbox.__setFetch = (fn) => { fetchHandler = fn; };
  sandbox.__setTranslate = (fn) => { translateHandler = fn; };
  return sandbox;
}

let passed = 0;
let failed = 0;
const failures = [];
function ok(name, cond, extra) {
  if (cond) { passed++; console.log('PASS  ' + name); }
  else { failed++; failures.push(name); console.log('FAIL  ' + name + (extra ? '  ' + extra : '')); }
}
function eq(name, got, want) {
  ok(name, JSON.stringify(got) === JSON.stringify(want),
     'got=' + JSON.stringify(got) + ' want=' + JSON.stringify(want));
}
function post(sb, body) {
  const e = { postData: { contents: JSON.stringify(body) } };
  const res = sb.doPost(e);
  return JSON.parse(res.content);
}
function lastChatBody(sb) {
  const c = sb.__calls.fetch.filter((f) => String(f.url).indexOf('chat/completions') >= 0);
  return c.length ? JSON.parse(c[c.length - 1].params.payload) : null;
}
function lastStt(sb) {
  const c = sb.__calls.fetch.filter((f) => String(f.url).indexOf('/audio/transcriptions') >= 0);
  return c.length ? c[c.length - 1] : null;
}

/* ------------------------------------------------------------------ */
console.log('==== 1. 버전 · ping ====');
{
  const sb = makeSandbox();
  const ping = JSON.parse(sb.doGet({ parameter: { api: 'ping' } }).content);
  ok('ping version v8', /^v8\b/.test(ping.version), ping.version);
  ok('ping sttModel gpt-4o-mini-transcribe', ping.sttModel === 'gpt-4o-mini-transcribe', ping.sttModel);
  ok('ping openaiConfigured', ping.openaiConfigured === true);
  eq('전사 endpoint 상수', sb.OPENAI_TRANSCRIBE_ENDPOINT, 'https://api.openai.com/v1/audio/transcriptions');
  eq('전사 모델 상수', sb.OPENAI_TRANSCRIBE_MODEL, 'gpt-4o-mini-transcribe');
  eq('전사 폴백 모델 상수', sb.OPENAI_TRANSCRIBE_FALLBACK_MODEL, 'whisper-1');
}

/* ------------------------------------------------------------------ */
console.log('==== 2. 환각 · 무음 필터 ====');
{
  const sb = makeSandbox();
  const bad = ['', '   ', '...', '!!!', '시청해주셔서 감사합니다', '시청해 주셔서 감사합니다.',
    '구독과 좋아요', '구독과 좋아요 부탁드립니다!', 'MBC 뉴스', 'MBC 뉴스입니다.',
    'Thank you for watching.', 'Thanks for watching!', 'Thanks for watching, please subscribe.',
    'Bye.', 'bye bye', '시청해주셔서 감사합니다 시청해주셔서 감사합니다'];
  for (const t of bad) ok('무음/환각으로 버림: "' + t + '"', sb.isHallucinationText_(t) === true);
  const good = ['오늘은 여호수아 1장 말씀입니다.', '하나님이 세상을 이처럼 사랑하사 독생자를 주셨으니',
    'Thank you, Lord, for your grace.', '아멘.', 'Let us read John chapter 3 verse 16.',
    'Thanks for watching over us, Lord.'];
  for (const t of good) ok('실제 말은 통과: "' + t + '"', sb.isHallucinationText_(t) === false);
  // prompt 에코(무음일 때 모델이 전사 prompt 를 그대로 되돌린 실제 사례)
  const prompt = sb.buildTranscribePrompt_('ko', [], '');
  ok('prompt 전체 에코를 환각으로 버림', sb.isHallucinationText_(prompt, prompt) === true);
  ok('prompt 앞부분 에코도 버림', sb.isHallucinationText_('한국어 장로교 주일 설교 말씀입니다. 성경 권명, 인명, 지명과 신학 용어(구속, 칭의, 성화, 언약, 대속)를 정확하게 받아쓰세요.', prompt) === true);
  ok('prompt 없는 일반 설교 문장은 통과', sb.isHallucinationText_('오늘은 여호수아 1장 말씀입니다.', prompt) === false);
}

/* ------------------------------------------------------------------ */
console.log('==== 3. 전사 prompt 구성 ====');
{
  const sb = makeSandbox();
  const pairs = sb.parseCustomGlossary_([{ ko: '딤낫 세라', en: 'Timnath-serah' }, { ko: '길갈', en: 'Gilgal' }]);
  const p = sb.buildTranscribePrompt_('ko', pairs, [{ srcText: '하나님께서 우리를 인도하십니다.', tgtText: 'God leads us.' }]);
  ok('한국어 설교 안내', p.indexOf('한국어 장로교 주일 설교') >= 0, p);
  ok('신학 용어 힌트', p.indexOf('구속') >= 0 && p.indexOf('칭의') >= 0 && p.indexOf('성화') >= 0);
  ok('오늘 설교 용어 포함', p.indexOf('딤낫 세라') >= 0 && p.indexOf('길갈') >= 0, p);
  ok('직전 문맥 포함', p.indexOf('하나님께서 우리를 인도하십니다.') >= 0, p);
  ok('prompt 길이 제한(400자 이하)', p.length <= 400, 'len=' + p.length);
  const pe = sb.buildTranscribePrompt_('en', pairs, 'The Lord is our shepherd.');
  ok('영어 안내', /English Presbyterian Sunday sermon/.test(pe) && pe.indexOf('Timnath-serah') >= 0, pe);
  const longPrev = sb.buildTranscribePrompt_('ko', [], '가나다라'.repeat(100));
  ok('긴 문맥은 잘라서 넣음', longPrev.length <= 400 && longPrev.indexOf('가나다라'.repeat(41)) < 0, 'len=' + longPrev.length);
}

/* ------------------------------------------------------------------ */
console.log('==== 4. 전사 호출 (multipart · 폴백) ====');
{
  const sb = makeSandbox();
  const r = sb.transcribeAudio_(AUDIO_B64, 'audio/webm', 'speech.webm', 'ko', [], '직전 문장', TEST_KEY);
  ok('전사 성공', r.ok === true && r.text === '오늘은 여호수아 1장 말씀입니다.' && r.model === 'gpt-4o-mini-transcribe', JSON.stringify(r));
  const c = lastStt(sb);
  ok('엔드포인트', c && c.url === 'https://api.openai.com/v1/audio/transcriptions');
  ok('Authorization 헤더 Bearer', c && c.params.headers.Authorization === 'Bearer ' + TEST_KEY);
  ok('multipart payload 객체 (Blob 파일 포함)', c && c.params.payload && typeof c.params.payload === 'object' && c.params.payload.file === sb.__calls.blobs[0]);
  eq('model', c.params.payload.model, 'gpt-4o-mini-transcribe');
  eq('language ko', c.params.payload.language, 'ko');
  ok('prompt 포함', String(c.params.payload.prompt).indexOf('직전 문장') >= 0, c.params.payload.prompt);
  const blob = sb.__calls.blobs[0];
  eq('Blob mime', blob.mime, 'audio/webm');
  eq('Blob 이름', blob.name, 'speech.webm');
  eq('Blob 바이트', Buffer.from(blob.bytes).toString(), 'FAKE-WEBM-AUDIO-BYTES');
  ok('muteHttpExceptions', c.params.muteHttpExceptions === true);
}
{
  // 첫 모델(gpt-4o-mini-transcribe) 400 → whisper-1 폴백
  let n = 0;
  const sb = makeSandbox({ fetch: (url, params) => {
    if (String(url).indexOf('/audio/transcriptions') >= 0) {
      n++;
      if (params.payload.model === 'gpt-4o-mini-transcribe') return { code: 400, body: { error: { message: 'unsupported' } } };
      return { code: 200, body: { text: 'whisper 로 전사한 문장' } };
    }
    return { code: 200, body: { choices: [{ message: { content: 'x' } }] } };
  }});
  const r = sb.transcribeAudio_(AUDIO_B64, 'audio/webm', 'speech.webm', 'en', [], '', TEST_KEY);
  ok('실패 시 whisper-1 폴백 성공', r.ok === true && r.model === 'whisper-1' && r.text === 'whisper 로 전사한 문장', JSON.stringify(r));
  eq('두 번 호출됨', n, 2);
  const langCall = sb.__calls.fetch[0];
  eq('영어는 language en', langCall.params.payload.language, 'en');
}
{
  // 둘 다 실패
  const sb = makeSandbox({ fetch: () => ({ code: 500, body: 'oops' }) });
  const r = sb.transcribeAudio_(AUDIO_B64, 'audio/webm', 'speech.webm', 'ko', [], '', TEST_KEY);
  ok('둘 다 실패하면 ok:false', r.ok === false && r.error === 'transcribe_failed', JSON.stringify(r));
}
{
  // 예외도 폴백
  let n = 0;
  const sb = makeSandbox({ fetch: (url, params) => {
    if (String(url).indexOf('/audio/transcriptions') >= 0) {
      n++;
      if (params.payload.model === 'gpt-4o-mini-transcribe') return new Error('boom');
      return { code: 200, body: { text: 'ok' } };
    }
    return { code: 200, body: {} };
  }});
  const r = sb.transcribeAudio_(AUDIO_B64, 'audio/webm', 'speech.webm', 'ko', [], '', TEST_KEY);
  ok('예외 시에도 whisper 폴백', r.ok === true && r.model === 'whisper-1', JSON.stringify(r));
}

/* ------------------------------------------------------------------ */
console.log('==== 5. doPost transcribe_and_translate ====');
{
  const sb = makeSandbox();
  const res = post(sb, {
    pin: '15015', room: 'aitest', action: 'transcribe_and_translate',
    audioBase64: AUDIO_B64, mimeType: 'audio/webm', filename: 'speech.webm',
    src: 'ko', tgt: 'en', prevContext: [{ srcText: '먼저 이 문장이 있었습니다.', tgtText: 'First sentence was here.' }]
  });
  ok('성공 응답 ok', res.ok === true, JSON.stringify(res));
  eq('seq 1', res.seq, 1);
  eq('src ko / tgt en', [res.src, res.tgt], ['ko', 'en']);
  eq('ko 전사문', res.ko, '오늘은 여호수아 1장 말씀입니다.');
  eq('en 번역문', res.en, 'Today we read Joshua chapter 1.');
  eq('engine openai', res.engine, 'openai');
  eq('sttModel 기록', res.sttModel, 'gpt-4o-mini-transcribe');
  ok('msStt · msTranslate · serverMs 숫자', typeof res.msStt === 'number' && typeof res.msTranslate === 'number' && typeof res.serverMs === 'number', JSON.stringify(res));
  const chat = lastChatBody(sb);
  ok('번역 프롬프트에 전사문', chat && chat.messages[1].content.indexOf('오늘은 여호수아 1장 말씀입니다.') >= 0);
  ok('번역 문맥에 prevContext', chat && chat.messages[1].content.indexOf('First sentence was here.') >= 0, chat && chat.messages[1].content);
  const stt = lastStt(sb);
  ok('전사 prompt 에 prevContext', String(stt.params.payload.prompt).indexOf('먼저 이 문장이 있었습니다.') >= 0, stt.params.payload.prompt);
  // 방 상태 확인
  const poll = JSON.parse(sb.doGet({ parameter: { api: 'poll', room: 'aitest', since: '0' } }).content);
  ok('방에 1줄 저장', poll.latestSeq === 1 && poll.lines.length === 1 && poll.lines[0].ko === res.ko && poll.lines[0].en === res.en, JSON.stringify(poll));
  // 같은 전사문이 10초 안에 또 오면 중복 저장 안 함
  const res2 = post(sb, {
    pin: '15015', room: 'aitest', action: 'transcribe_and_translate',
    audioBase64: AUDIO_B64, mimeType: 'audio/webm', filename: 'speech.webm', src: 'ko', tgt: 'en'
  });
  ok('10초 안 같은 문장은 duplicate', res2.ok && res2.duplicate === true && res2.seq === 1, JSON.stringify(res2));
  const poll2 = JSON.parse(sb.doGet({ parameter: { api: 'poll', room: 'aitest', since: '0' } }).content);
  ok('줄 수는 그대로 1', poll2.lines.length === 1 && poll2.latestSeq === 1);
  ok('응답에 API 키 노출 없음', JSON.stringify(res).indexOf(TEST_KEY) < 0 && JSON.stringify(poll).indexOf(TEST_KEY) < 0);
}
{
  // 무음/환각 → 저장 안 함, 번역 호출 안 함
  const sb = makeSandbox({ fetch: (url) => {
    if (String(url).indexOf('/audio/transcriptions') >= 0) return { code: 200, body: { text: '시청해주셔서 감사합니다.' } };
    return { code: 200, body: { choices: [{ message: { content: 'x' } }] } };
  }});
  const res = post(sb, {
    pin: '15015', room: 'aitest', action: 'transcribe_and_translate',
    audioBase64: AUDIO_B64, mimeType: 'audio/webm', filename: 'speech.webm', src: 'ko', tgt: 'en'
  });
  ok('환각이면 skipped', res.ok === true && res.skipped === true && res.skipReason === 'silence_or_hallucination', JSON.stringify(res));
  ok('환각이면 번역 요청 없음', sb.__calls.fetch.filter((f) => String(f.url).indexOf('chat/completions') >= 0).length === 0);
  const poll = JSON.parse(sb.doGet({ parameter: { api: 'poll', room: 'aitest', since: '0' } }).content);
  ok('환각이면 방에 저장 안 함', poll.latestSeq === 0 && poll.lines.length === 0);
}
{
  // 빈 전사도 skipped
  const sb = makeSandbox({ fetch: (url) => {
    if (String(url).indexOf('/audio/transcriptions') >= 0) return { code: 200, body: { text: '  ' } };
    return { code: 200, body: {} };
  }});
  const res = post(sb, { pin: '15015', room: 'aitest', action: 'transcribe_and_translate',
    audioBase64: AUDIO_B64, mimeType: 'audio/webm', filename: 'speech.webm', src: 'ko', tgt: 'en' });
  ok('빈 전사 skipped', res.ok === true && res.skipped === true, JSON.stringify(res));
}
{
  // 전사 응답이 prompt 에코면 skipped 로 버림
  const promptText = '한국어 장로교 주일 설교 말씀입니다. 성경 권명, 인명, 지명과 신학 용어(구속, 칭의, 성화, 언약, 대속)를 정확하게 받아쓰세요.';
  const sb = makeSandbox({ fetch: (url) => {
    if (String(url).indexOf('/audio/transcriptions') >= 0) return { code: 200, body: { text: promptText } };
    return { code: 200, body: { choices: [{ message: { content: 'x' } }] } };
  }});
  const res = post(sb, { pin: '15015', room: 'aitest', action: 'transcribe_and_translate',
    audioBase64: AUDIO_B64, mimeType: 'audio/webm', filename: 'speech.webm', src: 'ko', tgt: 'en' });
  ok('prompt 에코 전사는 skipped', res.ok === true && res.skipped === true && res.skipReason === 'silence_or_hallucination', JSON.stringify(res));
  ok('prompt 에코는 번역하지 않음', sb.__calls.fetch.filter((f) => String(f.url).indexOf('chat/completions') >= 0).length === 0);
  const poll = JSON.parse(sb.doGet({ parameter: { api: 'poll', room: 'aitest', since: '0' } }).content);
  ok('prompt 에코는 저장 안 함', poll.latestSeq === 0 && poll.lines.length === 0);
}
{
  // whisper 폴백 경로 전체
  const sb = makeSandbox({ fetch: (url, params) => {
    if (String(url).indexOf('/audio/transcriptions') >= 0) {
      if (params.payload.model === 'gpt-4o-mini-transcribe') return { code: 400, body: {} };
      return { code: 200, body: { text: '성령님께서 우리를 인도하십니다.' } };
    }
    return { code: 200, body: { choices: [{ message: { content: 'The Holy Spirit guides us.' } }] } };
  }});
  const res = post(sb, { pin: '15015', room: 'aitest', action: 'transcribe_and_translate',
    audioBase64: AUDIO_B64, mimeType: 'audio/webm', filename: 'speech.webm', src: 'ko', tgt: 'en' });
  ok('폴백 후 번역까지 성공', res.ok === true && res.sttModel === 'whisper-1' && res.ko === '성령님께서 우리를 인도하십니다.', JSON.stringify(res));
}
{
  // en → ko
  const sb = makeSandbox({ fetch: (url) => {
    if (String(url).indexOf('/audio/transcriptions') >= 0) return { code: 200, body: { text: 'The Lord is our shepherd.' } };
    return { code: 200, body: { choices: [{ message: { content: '주님은 우리의 목자이십니다.' } }] } };
  }});
  const res = post(sb, { pin: '15015', room: 'aitest', action: 'transcribe_and_translate',
    audioBase64: AUDIO_B64, mimeType: 'audio/webm', filename: 'speech.webm', src: 'en', tgt: 'ko' });
  ok('en→ko 전사·번역', res.ok === true && res.src === 'en' && res.tgt === 'ko' && res.ko === '주님은 우리의 목자이십니다.' && res.en === 'The Lord is our shepherd.', JSON.stringify(res));
  eq('영어 language', lastStt(sb).params.payload.language, 'en');
}
{
  // 오늘 설교 용어 전달
  const sb = makeSandbox({ fetch: (url) => {
    if (String(url).indexOf('/audio/transcriptions') >= 0) return { code: 200, body: { text: '이번 주는 딤낫 세라 말씀입니다.' } };
    return { code: 200, body: { choices: [{ message: { content: 'This week is the message from Timnath-serah.' } }] } };
  }});
  const res = post(sb, { pin: '15015', room: 'aitest', action: 'transcribe_and_translate',
    audioBase64: AUDIO_B64, mimeType: 'audio/webm', filename: 'speech.webm', src: 'ko', tgt: 'en',
    glossary: [{ ko: '딤낫 세라', en: 'Timnath-serah' }] });
  ok('glossary 적용', res.ok === true && res.en.indexOf('Timnath-serah') >= 0, JSON.stringify(res));
  ok('전사 prompt 에 용어', String(lastStt(sb).params.payload.prompt).indexOf('딤낫 세라') >= 0);
  const chat = lastChatBody(sb);
  ok('번역 prompt 에 용어', chat.messages[0].content.indexOf('딤낫 세라 = Timnath-serah') >= 0);
}
{
  // 오류 경로
  const sb = makeSandbox();
  eq('PIN 오류', post(sb, { pin: '0', room: 'aitest', action: 'transcribe_and_translate', audioBase64: AUDIO_B64 }).error, 'bad_pin');
  eq('오디오 없음', post(sb, { pin: '15015', room: 'aitest', action: 'transcribe_and_translate', src: 'ko', tgt: 'en' }).error, 'empty_audio');
  eq('오디오 너무 큼', post(sb, { pin: '15015', room: 'aitest', action: 'transcribe_and_translate', audioBase64: 'A'.repeat(sb.MAX_AUDIO_BASE64 + 4) }).error, 'audio_too_large');
  const sb2 = makeSandbox({ props: { HOST_PIN: '15015' } });
  eq('키 없음', post(sb2, { pin: '15015', room: 'aitest', action: 'transcribe_and_translate', audioBase64: AUDIO_B64 }).error, 'openai_not_configured');
  const sb3 = makeSandbox({ fetch: () => ({ code: 500, body: {} }) });
  eq('전사 실패', post(sb3, { pin: '15015', room: 'aitest', action: 'transcribe_and_translate', audioBase64: AUDIO_B64 }).error, 'transcribe_failed');
}
{
  // 기존 translate 액션은 그대로 동작
  const sb = makeSandbox();
  const res = post(sb, { pin: '15015', room: 'aitest', action: 'translate', text: '하나님은 사랑이시다.', src: 'ko', tgt: 'en' });
  ok('기존 translate 유지', res.ok === true && res.out === 'Today we read Joshua chapter 1.' && res.seq === 1, JSON.stringify(res));
  const batch = post(sb, { pin: '15015', room: 'aitest', action: 'translate', items: [{ text: '첫 문장입니다.', src: 'ko', tgt: 'en' }] });
  ok('기존 배치 translate 유지', batch.ok === true && batch.count === 1 && batch.results[0].seq === 2, JSON.stringify(batch));
}

console.log('\n==============================================');
console.log('RESULT: ' + (failed ? 'FAILURES PRESENT' : 'ALL PASS') + ' (' + passed + ' passed, ' + failed + ' failed)');
if (failures.length) console.log('FAILED: ' + failures.join(' | '));
process.exit(failed ? 1 : 0);
