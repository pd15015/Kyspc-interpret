#!/usr/bin/env node
/* eslint-disable no-console */
/**
 * OpenAI 설교 통역 · 자동 폴백 단위 테스트 (Node.js, v4)
 *
 * work/kyspc-interpret-backend/Code.gs 를 Apps Script 전역을 흉내 낸 vm 안에서 불러와
 * OpenAI 요청 본문(payload) 구성, 문맥(최근 2~3줄) 전달, 오늘 설교 용어 엄격 적용,
 * HTTP 오류·빈 응답·예외 시 LanguageApp 무료 번역으로의 자동 폴백, ping/번역 응답의
 * engine·openaiConfigured, 키 비노출을 검사한다.
 *
 * 실행:
 *   node tests/openai.test.js [Code.gs 경로]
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

function makeSandbox(opts) {
  opts = opts || {};
  const props = Object.assign({}, opts.props || {});
  const cache = opts.cache || new Map();
  const calls = { fetch: [], fetchAll: [], translate: [], logs: [] };
  let fetchHandler = opts.fetch || (() => ({ code: 200, body: { choices: [{ message: { content: 'ok' } }] } }));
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
    LanguageApp: {
      translate: (text, src, tgt) => {
        calls.translate.push({ text, src, tgt });
        return translateHandler(text, src, tgt);
      },
    },
    UrlFetchApp: {
      fetch: (url, params) => {
        calls.fetch.push({ url, params, via: 'fetch' });
        const r = fetchHandler(url, params);
        if (r instanceof Error) throw r;
        return {
          getResponseCode: () => r.code,
          getContentText: () => (typeof r.body === 'string' ? r.body : JSON.stringify(r.body)),
        };
      },
      fetchAll: (requests) => {
        calls.fetchAll.push(requests.length);
        return requests.map((req) => {
          calls.fetch.push({ url: req.url, params: req, via: 'fetchAll' });
          const r = fetchHandler(req.url, req);
          if (r instanceof Error) throw r;
          return {
            getResponseCode: () => r.code,
            getContentText: () => (typeof r.body === 'string' ? r.body : JSON.stringify(r.body)),
          };
        });
      },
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
  sandbox.__openaiOk = (content) => ({ code: 200, body: { choices: [{ message: { content } }] } });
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
function parsePayload(call) { return JSON.parse(call.params.payload); }
function sysMsg(payload) { return payload.messages.find((m) => m.role === 'system').content; }
function userMsg(payload) { return payload.messages.find((m) => m.role === 'user').content; }

/* ------------------------------------------------------------------ */
console.log('==== 1. OpenAI 요청 본문 (payload builder) ====');
{
  const sb = makeSandbox();
  const payload = sb.buildOpenAIPayload_('오늘은 구속과 성화의 은혜를 나눕니다.', 'ko', 'en', [], []);
  eq('모델', payload.model, 'gpt-4o-mini');
  eq('temperature 0', payload.temperature, 0);
  eq('max_tokens 300', payload.max_tokens, 300);
  eq('메시지 2개(system, user)', payload.messages.map((m) => m.role), ['system', 'user']);
  const sys = sysMsg(payload);
  for (const word of ['Protestant', 'Korean↔English', 'sermon', 'spoken', 'NIV/ESV',
                      'speech-to-text', '성령님', '구속=redemption', '성화=sanctification',
                      'Output ONLY', 'no quotes or commentary']) {
    ok('ko→en 시스템 프롬프트에 "' + word + '"', sys.indexOf(word) >= 0);
  }
  ok('ko→en 사용자 메시지에 원문', userMsg(payload).indexOf('오늘은 구속과 성화의 은혜를 나눕니다.') >= 0);
  ok('문맥 없을 때 Previous 없음', userMsg(payload).indexOf('Previous sermon lines') < 0);
}
{
  const sb = makeSandbox();
  const payload = sb.buildOpenAIPayload_('The Lord is our shepherd.', 'en', 'ko', [], []);
  const sys = sysMsg(payload);
  ok('en→ko 시스템 프롬프트에 자연스러운 한국어 설교 register', sys.indexOf('Korean church/sermon register') >= 0 && sys.indexOf('존댓말') >= 0);
  ok('en→ko도 Output ONLY', sys.indexOf('Output ONLY') >= 0 && sys.indexOf('Korean') >= 0);
  ok('en→ko는 NIV/ESV 지시 없음', sys.indexOf('NIV/ESV') < 0);
}
{
  const sb = makeSandbox();
  const pairs = [{ ko: '딤낫 세라', ko2: 'x', en: 'Timnath-serah' }, { ko: '길갈', en: 'Gilgal' }];
  const payload = sb.buildOpenAIPayload_('이번 주는 딤낫 세라입니다.', 'ko', 'en', pairs, [
    { srcText: '하나님께서 우리를 인도하십니다.', tgtText: 'God leads us.' },
    { srcText: '그분은 신실하십니다.', tgtText: 'He is faithful.' },
  ]);
  const sys = sysMsg(payload);
  ok('오늘 설교 용어가 시스템 프롬프트에 포함', sys.indexOf('딤낫 세라 = Timnath-serah') >= 0 && sys.indexOf('길갈 = Gilgal') >= 0);
  ok('glossary strictly 지시', sys.indexOf('strictly') >= 0);
  const u = userMsg(payload);
  ok('최근 문맥 원문·번역 포함', u.indexOf('Original: 하나님께서 우리를 인도하십니다.') >= 0 &&
     u.indexOf('Translation: God leads us.') >= 0 && u.indexOf('He is faithful.') >= 0);
  ok('문맥은 다시 번역하지 말라고 명시', u.indexOf('do not translate them again') >= 0);
  ok('이번 문장 원문 포함', u.indexOf('이번 주는 딤낫 세라입니다.') >= 0);
}

/* ------------------------------------------------------------------ */
console.log('\n==== 2. translateText_ — OpenAI 우선 사용 ====');
{
  const sb = makeSandbox({ props: { OPENAI_API_KEY: TEST_KEY } });
  sb.__setFetch(() => sb.__openaiOk('"By grace you have been saved."'));
  const t = sb.translateText_('오늘은 은혜로 구원받았습니다.', 'ko', 'en');
  eq('engine openai', t.engine, 'openai');
  eq('앞뒤 따옴표 제거', t.out, 'By grace you have been saved.');
  eq('원문 유지', t.text, '오늘은 은혜로 구원받았습니다.');
  eq('LanguageApp 호출 안 함', sb.__calls.translate.length, 0);
  eq('UrlFetchApp 호출 1회', sb.__calls.fetch.length, 1);
  const c = sb.__calls.fetch[0];
  eq('요청 주소', c.url, 'https://api.openai.com/v1/chat/completions');
  eq('POST', c.params.method, 'post');
  eq('contentType JSON', c.params.contentType, 'application/json');
  eq('Authorization Bearer', c.params.headers.Authorization, 'Bearer ' + TEST_KEY);
  eq('muteHttpExceptions', c.params.muteHttpExceptions, true);
  eq('payload model', parsePayload(c).model, 'gpt-4o-mini');
  eq('payload temperature', parsePayload(c).temperature, 0);
  eq('payload max_tokens', parsePayload(c).max_tokens, 300);
  ok('glossaryHits는 무료 경로와 같은 계산(은혜)', t.glossaryHits === 1, 'hits=' + t.glossaryHits);
}
{
  const sb = makeSandbox({ props: { OPENAI_API_KEY: TEST_KEY } });
  sb.__setFetch(() => sb.__openaiOk('주님은 우리의 목자이시며 우리는 은혜를 받습니다.'));
  const t = sb.translateText_('The Lord is our shepherd and we receive grace.', 'en', 'ko');
  eq('en→ko engine openai', t.engine, 'openai');
  eq('en→ko 번역문', t.out, '주님은 우리의 목자이시며 우리는 은혜를 받습니다.');
  eq('en→ko 원문', t.text, 'The Lord is our shepherd and we receive grace.');
  ok('en→ko payload에 한국어 지시', sysMsg(parsePayload(sb.__calls.fetch[0])).indexOf('Korean church/sermon register') >= 0);
}
{
  const sb = makeSandbox({ props: { OPENAI_API_KEY: TEST_KEY } });
  sb.__setFetch(() => sb.__openaiOk('The Holy Spirit is with us.'));
  sb.translateText_('성령 님이 함께하십니다.', 'ko', 'en');
  const u = userMsg(parsePayload(sb.__calls.fetch[0]));
  ok('STT 보정(성령 님→성령님) 후 OpenAI에 전달', u.indexOf('성령님이 함께하십니다.') >= 0, u);
  ok('화면 원문은 보정하지 않음', sb.translateText_('성령 님이 함께하십니다.', 'ko', 'en').text === '성령 님이 함께하십니다.');
}
{
  const sb = makeSandbox({ props: { OPENAI_API_KEY: TEST_KEY } });
  sb.__setFetch(() => sb.__openaiOk('This Sunday we read Timnath-serah.'));
  const prior = [
    { srcText: '어제 여호수아를 읽었습니다.', tgtText: 'Yesterday we read Joshua.' },
    { srcText: '오늘은 딤낫 세라입니다.', tgtText: 'Today is Timnath-serah.' },
  ];
  const t = sb.translateText_('이번 주는 딤낫 세라입니다.', 'ko', 'en', [{ ko: '딤낫 세라', en: 'Timnath-serah' }], prior);
  eq('문맥과 함께 OpenAI 사용', t.engine, 'openai');
  const u = userMsg(parsePayload(sb.__calls.fetch[0]));
  ok('prior context가 user 메시지에 포함', u.indexOf('Yesterday we read Joshua.') >= 0 && u.indexOf('Today is Timnath-serah.') >= 0, u);
  const sys = sysMsg(parsePayload(sb.__calls.fetch[0]));
  ok('custom glossary가 system 메시지에 포함', sys.indexOf('딤낫 세라 = Timnath-serah') >= 0);
}

/* ------------------------------------------------------------------ */
console.log('\n==== 2-1. v5 지연시간 단축 — 용어 필터·문맥 2줄·짧은 문맥·프롬프트 경량화 ====');
{
  const sb = makeSandbox();
  eq('CONTEXT_LINES 2', sb.CONTEXT_LINES, 2);
  eq('CONTEXT_LINE_MAX 140', sb.CONTEXT_LINE_MAX, 140);
  eq('OPENAI_TEMPERATURE 0', sb.OPENAI_TEMPERATURE, 0);
  const all = [{ ko: '딤낫 세라', en: 'Timnath-serah' }, { ko: '길갈', en: 'Gilgal' }];
  const rel = sb.relevantCustomPairs_('이번 주는 딤낫 세라입니다.', all, 'ko');
  eq('문장에 나온 용어만 남긴다', rel.length, 1);
  eq('남은 용어', rel[0].ko, '딤낫 세라');
  eq('나온 용어가 없으면 빈 배열', sb.relevantCustomPairs_('은혜를 나눕니다.', all, 'ko'), []);
  const relEn = sb.relevantCustomPairs_('Let us go to Gilgal today.', all, 'en');
  eq('en→ko 는 영어 용어로 거른다', relEn.length, 1);
  eq('en→ko 남은 용어', relEn[0].en, 'Gilgal');
}
{
  const sb = makeSandbox({ props: { OPENAI_API_KEY: TEST_KEY } });
  sb.__setFetch(() => sb.__openaiOk('This week we read Timnath-serah.'));
  const many = [{ ko: '딤낫 세라', en: 'Timnath-serah' }];
  for (let i = 0; i < 60; i++) many.push({ ko: '용어' + i, en: 'Term' + i });
  sb.translateText_('이번 주는 딤낫 세라입니다.', 'ko', 'en', many);
  const sys = sysMsg(parsePayload(sb.__calls.fetch[0]));
  ok('관련 용어는 프롬프트에 포함', sys.indexOf('딤낫 세라 = Timnath-serah') >= 0);
  ok('문장에 없는 용어는 프롬프트에서 뺐다', sys.indexOf('용어59 = Term59') < 0);
  ok('시스템 프롬프트가 짧다(700자 이하)', sys.length <= 700, 'len=' + sys.length);
}
{
  const sb = makeSandbox({ props: { OPENAI_API_KEY: TEST_KEY } });
  sb.__setFetch(() => sb.__openaiOk('Grace.'));
  const longSrc = '가'.repeat(300), longTgt = 'g'.repeat(300);
  sb.translateText_('은혜입니다.', 'ko', 'en', null, [
    { srcText: longSrc, tgtText: longTgt },
    { srcText: '짧은 문맥', tgtText: 'Short context' },
  ]);
  const u = userMsg(parsePayload(sb.__calls.fetch[0]));
  ok('긴 문맥 줄은 140자로 줄인다', u.indexOf('가'.repeat(140)) < 0 && u.indexOf('…') >= 0);
  ok('짧은 문맥 줄은 그대로', u.indexOf('Original: 짧은 문맥') >= 0);
}
{
  const sb = makeSandbox();
  const lines = [1, 2, 3].map((seq) => ({ seq, src: 'ko', tgt: 'en', ko: '원문' + seq, en: 'Text' + seq }));
  const p = sb.buildPriorLines_({ lines }, 'ko', 'en');
  ok('기본 문맥은 최근 2줄', p.length === 2 && p[0].srcText === '원문2' && p[1].srcText === '원문3', JSON.stringify(p));
}

/* ------------------------------------------------------------------ */
console.log('\n==== 3. 자동 폴백 — HTTP 오류 · 빈 응답 · 예외 · 용어 누락 ====');
function freeTranslateText(text) { return 'FREE[' + text + ']'; }
{
  const sb = makeSandbox({ props: { OPENAI_API_KEY: TEST_KEY }, translate: freeTranslateText });
  sb.__setFetch(() => ({ code: 500, body: { error: { message: 'server error' } } }));
  const t = sb.translateText_('오늘은 은혜입니다.', 'ko', 'en');
  eq('HTTP 500 → engine google', t.engine, 'google');
  ok('HTTP 500 → LanguageApp 폴백 출력', t.out.indexOf('FREE[') === 0, t.out);
  eq('HTTP 500 → LanguageApp 1회 호출', sb.__calls.translate.length, 1);
}
{
  const sb = makeSandbox({ props: { OPENAI_API_KEY: TEST_KEY }, translate: freeTranslateText });
  sb.__setFetch(() => ({ code: 429, body: 'rate limited' }));
  const t = sb.translateText_('The Lord is good.', 'en', 'ko');
  eq('HTTP 429 en→ko → engine google', t.engine, 'google');
  eq('HTTP 429 en→ko → LanguageApp 직접 폴백', t.out, 'FREE[The Lord is good.]');
  eq('en→ko 폴백 src/tgt', [sb.__calls.translate[0].src, sb.__calls.translate[0].tgt], ['en', 'ko']);
}
{
  const sb = makeSandbox({ props: { OPENAI_API_KEY: TEST_KEY }, translate: freeTranslateText });
  sb.__setFetch(() => sb.__openaiOk('   '));
  const t = sb.translateText_('오늘은 은혜입니다.', 'ko', 'en');
  eq('빈 응답 → engine google', t.engine, 'google');
  ok('빈 응답 → 폴백 출력', t.out.indexOf('FREE[') === 0, t.out);
}
{
  const sb = makeSandbox({ props: { OPENAI_API_KEY: TEST_KEY }, translate: freeTranslateText });
  sb.__setFetch(() => sb.__openaiOk(''));
  const t = sb.translateText_('오늘은 은혜입니다.', 'ko', 'en');
  eq('빈 문자열 응답 → engine google', t.engine, 'google');
}
{
  const sb = makeSandbox({ props: { OPENAI_API_KEY: TEST_KEY }, translate: freeTranslateText });
  sb.__setFetch(() => new Error('DNS error'));
  const t = sb.translateText_('오늘은 은혜입니다.', 'ko', 'en');
  eq('예외 → engine google', t.engine, 'google');
  ok('예외 → 폴백 출력', t.out.indexOf('FREE[') === 0, t.out);
}
{
  const sb = makeSandbox({ props: { OPENAI_API_KEY: TEST_KEY }, translate: freeTranslateText });
  sb.__setFetch(() => ({ code: 200, body: 'not json at all' }));
  const t = sb.translateText_('오늘은 은혜입니다.', 'ko', 'en');
  eq('깨진 JSON → engine google', t.engine, 'google');
}
{
  const sb = makeSandbox({ props: { OPENAI_API_KEY: TEST_KEY }, translate: freeTranslateText });
  sb.__setFetch(() => sb.__openaiOk('This Sunday we read the place.'));
  const t = sb.translateText_('이번 주는 딤낫 세라입니다.', 'ko', 'en', [{ ko: '딤낫 세라', en: 'Timnath-serah' }]);
  eq('오늘 설교 용어 누락 → 폴백 engine google', t.engine, 'google');
  ok('오늘 설교 용어 누락 → 폴백 출력', t.out.indexOf('FREE[') === 0, t.out);
}
{
  // 기본 용어집만 있을 때는 glossarySatisfied_가 OpenAI 출력을 막지 않는다
  const sb = makeSandbox();
  ok('custom 없음 → glossarySatisfied_ true', sb.glossarySatisfied_('ko', 'en', '아무 말', 'anything', []) === true);
  ok('custom 포함 → true', sb.glossarySatisfied_('ko', 'en', '딤낫 세라', 'We read Timnath-serah.', [{ ko: '딤낫 세라', en: 'Timnath-serah' }]) === true);
  ok('custom 누락 → false', sb.glossarySatisfied_('ko', 'en', '딤낫 세라', 'We read the place.', [{ ko: '딤낫 세라', en: 'Timnath-serah' }]) === false);
  ok('영어 원문에 영어 용어 있으면 한국어 용어 요구', sb.glossarySatisfied_('en', 'ko', 'Go to Gilgal.', '길갈로 갑니다.', [{ ko: '길갈', en: 'Gilgal' }]) === true);
  ok('en→ko custom 누락 → false', sb.glossarySatisfied_('en', 'ko', 'Go to Gilgal.', '그곳으로 갑니다.', [{ ko: '길갈', en: 'Gilgal' }]) === false);
}
{
  const sb = makeSandbox({ props: {}, translate: freeTranslateText });
  const t = sb.translateText_('오늘은 은혜입니다.', 'ko', 'en');
  eq('키 없음 → engine google', t.engine, 'google');
  eq('키 없음 → UrlFetchApp 호출 없음', sb.__calls.fetch.length, 0);
  eq('키 없음 → LanguageApp 사용', sb.__calls.translate.length, 1);
}

/* ------------------------------------------------------------------ */
console.log('\n==== 4. 방 문맥 추출 (buildPriorLines_) ====');
{
  const sb = makeSandbox();
  const lines = [
    { seq: 1, src: 'ko', tgt: 'en', ko: '첫째', en: 'First' },
    { seq: 2, src: 'ko', tgt: 'en', ko: '둘째', en: 'Second' },
    { seq: 3, src: 'en', tgt: 'ko', ko: '셋째', en: 'Third' },
    { seq: 4, src: 'ko', tgt: 'en', ko: '넷째', en: 'Fourth' },
    { seq: 5, src: 'ko', tgt: 'en', ko: '다섯째', en: 'Fifth' },
  ];
  const p = sb.buildPriorLines_({ lines }, 'ko', 'en', 3);
  eq('같은 방향 최근 3줄만', p.map((x) => x.srcText), ['둘째', '넷째', '다섯째']);
  eq('오래된 순(시간 순)', p.map((x) => x.tgtText), ['Second', 'Fourth', 'Fifth']);
  const p2 = sb.buildPriorLines_({ lines }, 'en', 'ko', 3);
  eq('다른 방향도 같은 방향만', p2.map((x) => x.srcText), ['Third']);
  eq('빈 상태', sb.buildPriorLines_({ lines: [] }, 'ko', 'en', 3), []);
}

/* ------------------------------------------------------------------ */
console.log('\n==== 5. doGet ping · doPost 응답의 engine ====');
{
  const sb = makeSandbox({ props: { OPENAI_API_KEY: TEST_KEY } });
  const ping = JSON.parse(sb.doGet({ parameter: { api: 'ping' } }).content);
  eq('ping version', ping.version, sb.VERSION);
  eq('ping openaiConfigured true', ping.openaiConfigured, true);
  eq('ping engine openai', ping.engine, 'openai');
  eq('ping glossaryTerms 유지', ping.glossaryTerms, sb.BUILTIN_GLOSSARY.length);
  eq('ping pairs 유지', ping.pairs, ['ko>en', 'en>ko']);
  ok('ping 응답에 키 없음', JSON.stringify(ping).indexOf(TEST_KEY) < 0);
}
{
  const sb = makeSandbox({ props: {} });
  const ping = JSON.parse(sb.doGet({ parameter: { api: 'ping' } }).content);
  eq('ping openaiConfigured false', ping.openaiConfigured, false);
  eq('ping engine google', ping.engine, 'google');
  eq('ping version 동일', ping.version, sb.VERSION);
}
{
  const sb = makeSandbox({ props: { OPENAI_API_KEY: TEST_KEY } });
  sb.__setFetch(() => sb.__openaiOk('Today, we share the grace of redemption and sanctification.'));
  // 방에 이전 문장 2개를 미리 넣어 둔다
  sb.__cache.set('room_main', JSON.stringify({
    latestSeq: 2,
    lines: [
      { seq: 1, ts: 1, src: 'ko', tgt: 'en', ko: '여호수아가 백성을 이끌었습니다.', en: 'Joshua led the people.' },
      { seq: 2, ts: 2, src: 'ko', tgt: 'en', ko: '그는 하나님께 순종했습니다.', en: 'He obeyed God.' },
    ],
    interim: null,
  }));
  const res = JSON.parse(sb.doPost({
    postData: { contents: JSON.stringify({ action: 'translate', pin: '15015', room: 'main',
      src: 'ko', tgt: 'en', text: '오늘은 구속과 성화의 은혜를 나눕니다.' }) },
  }).content);
  eq('translate ok', res.ok, true);
  eq('translate seq 3', res.seq, 3);
  eq('translate engine openai', res.engine, 'openai');
  eq('translate out', res.out, 'Today, we share the grace of redemption and sanctification.');
  ok('응답에 번역 구간 시간(msTranslate)', typeof res.msTranslate === 'number' && res.msTranslate >= 0);
  ok('응답에 서버 처리 시간(serverMs)', typeof res.serverMs === 'number' && res.serverMs >= 0);
  eq('translate ko/en', [res.ko, res.en], ['오늘은 구속과 성화의 은혜를 나눕니다.', 'Today, we share the grace of redemption and sanctification.']);
  const u = userMsg(parsePayload(sb.__calls.fetch[0]));
  ok('방의 이전 문장이 OpenAI 문맥으로 전달됨', u.indexOf('Joshua led the people.') >= 0 && u.indexOf('He obeyed God.') >= 0, u);
  ok('translate 응답에 키 없음', JSON.stringify(res).indexOf(TEST_KEY) < 0);
  const stored = JSON.parse(sb.__cache.get('room_main'));
  eq('저장된 줄 engine openai', stored.lines[2].engine, 'openai');
  eq('저장된 줄 수', stored.lines.length, 3);

  // 같은 문장 재전송 → duplicate + engine
  const dup = JSON.parse(sb.doPost({
    postData: { contents: JSON.stringify({ action: 'translate', pin: '15015', room: 'main',
      src: 'ko', tgt: 'en', text: '오늘은 구속과 성화의 은혜를 나눕니다.' }) },
  }).content);
  eq('중복 문장 duplicate', dup.duplicate, true);
  eq('중복 응답에도 engine', dup.engine, 'openai');

  // interim 응답에도 engine
  sb.__setFetch(() => sb.__openaiOk('The grace of redemption.'));
  const it = JSON.parse(sb.doPost({
    postData: { contents: JSON.stringify({ action: 'interim', pin: '15015', room: 'main',
      src: 'ko', tgt: 'en', text: '구속의 은혜' }) },
  }).content);
  eq('interim ok', it.ok, true);
  eq('interim engine openai', it.engine, 'openai');
}
{
  // 폴백을 doPost 전체 흐름으로 확인
  const sb = makeSandbox({ props: { OPENAI_API_KEY: TEST_KEY }, translate: freeTranslateText });
  sb.__setFetch(() => ({ code: 503, body: 'unavailable' }));
  const res = JSON.parse(sb.doPost({
    postData: { contents: JSON.stringify({ action: 'translate', pin: '15015', room: 'main',
      src: 'ko', tgt: 'en', text: '오늘은 은혜입니다.' }) },
  }).content);
  eq('doPost 폴백 ok', res.ok, true);
  eq('doPost 폴백 engine google', res.engine, 'google');
  ok('doPost 폴백 출력', res.out.indexOf('FREE[') === 0, res.out);
}
{
  // verify 응답
  const sb = makeSandbox({ props: { OPENAI_API_KEY: TEST_KEY } });
  const v = JSON.parse(sb.doPost({
    postData: { contents: JSON.stringify({ action: 'verify', pin: '15015' }) },
  }).content);
  eq('verify ok', v.ok, true);
  eq('verify openaiConfigured true', v.openaiConfigured, true);
  eq('verify version', v.version, sb.VERSION);
}
{
  // clear 는 그대로 동작
  const sb = makeSandbox({ props: { OPENAI_API_KEY: TEST_KEY } });
  sb.__cache.set('room_main', JSON.stringify({ latestSeq: 1, lines: [], interim: null }));
  const c = JSON.parse(sb.doPost({
    postData: { contents: JSON.stringify({ action: 'clear', pin: '15015', room: 'main' }) },
  }).content);
  eq('clear ok', c.cleared, true);
  eq('clear 후 캐시 없음', sb.__cache.has('room_main'), false);
}
{
  // 키는 로그·응답 어디에도 남지 않는다
  const sb = makeSandbox({ props: { OPENAI_API_KEY: TEST_KEY } });
  sb.__setFetch(() => sb.__openaiOk('Grace.'));
  const r1 = sb.doGet({ parameter: { api: 'ping' } }).content;
  sb.translateText_('은혜', 'ko', 'en');
  const logs = sb.__calls.logs.join('\n');
  ok('Logger 로그에 키 없음', logs.indexOf(TEST_KEY) < 0);
  ok('응답에 키 없음', r1.indexOf(TEST_KEY) < 0);
}

/* ------------------------------------------------------------------ */
console.log('\n==== 6. v6 병렬 배치 번역 (items → fetchAll → 순서대로 개별 줄) ====');
function srcOfPayload(payload) {
  const u = payload.messages.find((m) => m.role === 'user').content;
  const mark = 'Translate:\n';
  const i = u.lastIndexOf(mark);
  return i >= 0 ? u.slice(i + mark.length).trim() : u;
}
{
  // 4문장 배치: OpenAI 요청 4개를 fetchAll 한 번으로 '동시에' 보내고, 원래 순서대로 별도 줄(seq)로 저장
  const sb = makeSandbox({ props: { OPENAI_API_KEY: TEST_KEY }, translate: freeTranslateText });
  sb.__setFetch((url, params) => sb.__openaiOk('EN<' + srcOfPayload(parsePayload({ params })).slice(0, 20) + '>'));
  sb.__cache.set('room_main', JSON.stringify({
    latestSeq: 1,
    lines: [{ seq: 1, ts: 1, src: 'ko', tgt: 'en', ko: '이전 문장입니다.', en: 'This is the previous sentence.' }],
    interim: null,
  }));
  const items = [
    { text: '첫 번째 문장입니다', src: 'ko', tgt: 'en' },
    { text: '두 번째 문장입니다', src: 'ko', tgt: 'en' },
    { text: '세 번째 문장입니다', src: 'ko', tgt: 'en' },
    { text: '네 번째 문장입니다', src: 'ko', tgt: 'en' },
  ];
  const res = JSON.parse(sb.doPost({
    postData: { contents: JSON.stringify({ action: 'translate', pin: '15015', room: 'main', items }) },
  }).content);
  eq('배치 ok', res.ok, true);
  eq('배치 count 4', res.count, 4);
  eq('배치 results 4개', res.results.length, 4);
  eq('결과는 원래 순서(ko)', res.results.map((r) => r.ko), items.map((it) => it.text));
  eq('seq 는 2,3,4,5 로 각각 따로', res.results.map((r) => r.seq), [2, 3, 4, 5]);
  ok('모든 항목 engine openai', res.results.every((r) => r.engine === 'openai'), JSON.stringify(res.results.map((r) => r.engine)));
  ok('각 항목 번역문이 자기 문장의 것', res.results.every((r, i) => r.en.indexOf(items[i].text.slice(0, 8)) >= 0), JSON.stringify(res.results.map((r) => r.en)));
  eq('fetchAll 한 번만 호출', sb.__calls.fetchAll, [4]);
  eq('단건 fetch 는 쓰지 않음', sb.__calls.fetch.filter((c) => c.via === 'fetch').length, 0);
  eq('fetchAll 요청 4개 모두 OpenAI 엔드포인트', sb.__calls.fetch.filter((c) => c.via === 'fetchAll').map((c) => c.url),
     Array(4).fill('https://api.openai.com/v1/chat/completions'));
  ok('fetchAll 요청에 Bearer 키', sb.__calls.fetch.filter((c) => c.via === 'fetchAll').every((c) => c.params.headers.Authorization === 'Bearer ' + TEST_KEY));
  ok('응답에 ms/serverMs', typeof res.serverMs === 'number' && res.serverMs >= 0);
  ok('배치 응답에 키 없음', JSON.stringify(res).indexOf(TEST_KEY) < 0);
  const stored = JSON.parse(sb.__cache.get('room_main'));
  eq('저장된 줄 수(기존 1 + 배치 4)', stored.lines.length, 5);
  eq('저장된 줄 seq 순서', stored.lines.map((l) => l.seq), [1, 2, 3, 4, 5]);
  eq('저장된 원문 순서', stored.lines.slice(1).map((l) => l.ko), items.map((it) => it.text));
  ok('저장된 줄 모두 engine openai', stored.lines.slice(1).every((l) => l.engine === 'openai'));
  eq('배치에서 LanguageApp 폴백 호출 없음', sb.__calls.translate.length, 0);
  // 요청 문맥: 첫 항목은 방의 이전 문장, 두 번째 항목은 같은 배치 앞 문장 원문을 참고 문맥으로 받는다
  const users = sb.__calls.fetch.map((c) => userMsg(parsePayload({ params: c.params })));
  ok('첫 항목 문맥에 방의 이전 문장', users[0].indexOf('This is the previous sentence.') >= 0, users[0]);
  ok('두 번째 항목 문맥에 배치 앞 문장 원문', users[1].indexOf('Original (context only): 첫 번째 문장입니다') >= 0, users[1]);
  // 같은 배치를 다시 보내면 10초 중복 규칙으로 새 줄을 만들지 않는다
  const dup = JSON.parse(sb.doPost({
    postData: { contents: JSON.stringify({ action: 'translate', pin: '15015', room: 'main', items }) },
  }).content);
  eq('배치 재전송은 모두 duplicate', dup.results.map((r) => !!r.duplicate), [true, true, true, true]);
  eq('중복 때 줄이 늘지 않음', JSON.parse(sb.__cache.get('room_main')).lines.length, 5);
}
{
  // dir 형식({dir:'ko>en'}, {dir:{src,tgt}})과 혼합 방향도 지원
  const sb = makeSandbox({ props: { OPENAI_API_KEY: TEST_KEY }, translate: freeTranslateText });
  sb.__setFetch((url, params) => {
    const p = parsePayload({ params });
    const sys = sysMsg(p);
    const src = srcOfPayload(p);
    return sb.__openaiOk(sys.indexOf('into natural spoken English') >= 0 ? 'EN:' + src : 'KO:' + src);
  });
  const res = JSON.parse(sb.doPost({
    postData: { contents: JSON.stringify({ action: 'translate', pin: '15015', room: 'main', items: [
      { text: '한국어 문장입니다', dir: 'ko>en' },
      { text: 'The Lord is my shepherd.', dir: { src: 'en', tgt: 'ko' } },
      { text: '방향 없는 문장', src: 'ko', tgt: 'en' },
    ] }) },
  }).content);
  eq('dir 항목 3개 결과', res.count, 3);
  eq('ko>en 항목 ko/en', [res.results[0].ko, res.results[0].en], ['한국어 문장입니다', 'EN:한국어 문장입니다']);
  eq('en>ko 항목 ko/en', [res.results[1].ko, res.results[1].en], ['KO:The Lord is my shepherd.', 'The Lord is my shepherd.']);
  eq('항목별 방향 src/tgt', res.results.map((r) => [r.src, r.tgt]), [['ko', 'en'], ['en', 'ko'], ['ko', 'en']]);
  eq('혼합 방향 seq 순서', res.results.map((r) => r.seq), [1, 2, 3]);
}
{
  // 실패한 항목만 무료 폴백, 나머지는 OpenAI 유지
  const sb = makeSandbox({ props: { OPENAI_API_KEY: TEST_KEY }, translate: freeTranslateText });
  sb.__setFetch((url, params) => {
    const src = srcOfPayload(parsePayload({ params }));
    if (src.indexOf('실패할') >= 0) return { code: 500, body: { error: { message: 'boom' } } };
    return sb.__openaiOk('OPENAI:' + src);
  });
  const res = JSON.parse(sb.doPost({
    postData: { contents: JSON.stringify({ action: 'translate', pin: '15015', room: 'main', items: [
      { text: '성공할 첫 문장입니다', src: 'ko', tgt: 'en' },
      { text: '실패할 두 번째 문장입니다', src: 'ko', tgt: 'en' },
      { text: '성공할 세 번째 문장입니다', src: 'ko', tgt: 'en' },
    ] }) },
  }).content);
  eq('부분 실패 배치도 ok', res.ok, true);
  eq('항목별 engine', res.results.map((r) => r.engine), ['openai', 'google', 'openai']);
  ok('실패 항목만 무료 번역', res.results[1].out.indexOf('FREE[') === 0, res.results[1].out);
  eq('LanguageApp 호출은 실패 항목 1개만', sb.__calls.translate.length, 1);
  eq('폴백 호출 원문', sb.__calls.translate[0].text, '실패할 두 번째 문장입니다');
  eq('순서 유지 seq', res.results.map((r) => r.seq), [1, 2, 3]);
}
{
  // fetchAll 전체 예외 → 모든 항목을 무료 번역으로 폴백하고 순서는 유지
  const sb = makeSandbox({ props: { OPENAI_API_KEY: TEST_KEY }, translate: freeTranslateText });
  sb.__setFetch(() => new Error('fetchAll network error'));
  const res = JSON.parse(sb.doPost({
    postData: { contents: JSON.stringify({ action: 'translate', pin: '15015', room: 'main', items: [
      { text: '첫 문장', src: 'ko', tgt: 'en' }, { text: '둘째 문장', src: 'ko', tgt: 'en' },
    ] }) },
  }).content);
  eq('fetchAll 예외에도 배치 ok', res.ok, true);
  eq('모두 google 폴백', res.results.map((r) => r.engine), ['google', 'google']);
  ok('폴백 번역문', res.results.every((r) => r.out.indexOf('FREE[') === 0));
  eq('폴백 호출 2회(항목당 1회)', sb.__calls.translate.length, 2);
  eq('폴백 순서 유지', res.results.map((r) => r.ko), ['첫 문장', '둘째 문장']);
}
{
  // 오늘 설교 용어: 한→영 항목에만 적용, 용어가 빠진 항목만 폴백
  const sb = makeSandbox({ props: { OPENAI_API_KEY: TEST_KEY }, translate: freeTranslateText });
  sb.__setFetch((url, params) => {
    const p = parsePayload({ params });
    const sys = sysMsg(p);
    const src = srcOfPayload(p);
    if (src.indexOf('딤낫 세라') >= 0 && sys.indexOf('Timnath-serah') >= 0) return sb.__openaiOk('We read Timnath-serah.');
    if (src.indexOf('딤낫 세라') >= 0) return sb.__openaiOk('We read the place.');   // 용어 누락
    return sb.__openaiOk('EN:' + src);
  });
  const res = JSON.parse(sb.doPost({
    postData: { contents: JSON.stringify({ action: 'translate', pin: '15015', room: 'main',
      glossary: [{ ko: '딤낫 세라', en: 'Timnath-serah' }],
      items: [
        { text: '이번 주는 딤낫 세라입니다', src: 'ko', tgt: 'en' },
        { text: '은혜를 나눕니다', src: 'ko', tgt: 'en' },
      ] }) },
  }).content);
  eq('용어 포함 항목은 openai + 용어 반영', [res.results[0].engine, res.results[0].en], ['openai', 'We read Timnath-serah.']);
  eq('용어 없는 항목도 openai', res.results[1].engine, 'openai');
  eq('용어 빠짐 없어 LanguageApp 은 안 씀', sb.__calls.translate.length, 0);
  // 용어가 빠진 출력은 glossarySatisfied_ 로 걸러 폴백된다
  const sb2 = makeSandbox({ props: { OPENAI_API_KEY: TEST_KEY }, translate: freeTranslateText });
  sb2.__setFetch(() => sb2.__openaiOk('We read the place.'));
  const r2 = JSON.parse(sb2.doPost({
    postData: { contents: JSON.stringify({ action: 'translate', pin: '15015', room: 'main',
      glossary: [{ ko: '딤낫 세라', en: 'Timnath-serah' }],
      items: [{ text: '이번 주는 딤낫 세라입니다', src: 'ko', tgt: 'en' }] }) },
  }).content);
  eq('용어 누락 항목은 무료 폴백', r2.results[0].engine, 'google');
}
{
  // 키 없음·항목 상한·빈 항목·Pin 검증
  const sb = makeSandbox({ props: {}, translate: freeTranslateText });
  const res = JSON.parse(sb.doPost({
    postData: { contents: JSON.stringify({ action: 'translate', pin: '15015', room: 'main', items: [
      { text: '키 없이 첫 문장', src: 'ko', tgt: 'en' }, { text: '키 없이 둘째 문장', src: 'ko', tgt: 'en' },
    ] }) },
  }).content);
  eq('키 없음 배치도 ok', res.ok, true);
  eq('키 없음 → fetchAll 0회', sb.__calls.fetchAll.length, 0);
  eq('키 없음 → 모두 google', res.results.map((r) => r.engine), ['google', 'google']);
  eq('키 없음 → 순서 유지', res.results.map((r) => r.ko), ['키 없이 첫 문장', '키 없이 둘째 문장']);
  const sb2 = makeSandbox({ props: { OPENAI_API_KEY: TEST_KEY } });
  sb2.__setFetch(() => sb2.__openaiOk('ok'));
  const many = [];
  for (let i = 0; i < 12; i++) many.push({ text: '문장 ' + i, src: 'ko', tgt: 'en' });
  const rm = JSON.parse(sb2.doPost({
    postData: { contents: JSON.stringify({ action: 'translate', pin: '15015', room: 'main', items: many }) },
  }).content);
  eq('항목이 상한(8)을 넘으면 8개만 처리', rm.count, 8);
  eq('상한 초과 시 fetchAll 도 8개', sb2.__calls.fetchAll, [8]);
  const empty = JSON.parse(sb2.doPost({
    postData: { contents: JSON.stringify({ action: 'translate', pin: '15015', room: 'main', items: [{ text: '   ' }] }) },
  }).content);
  eq('빈 항목만 있으면 empty_text', empty.error, 'empty_text');
  const badpin = JSON.parse(sb2.doPost({
    postData: { contents: JSON.stringify({ action: 'translate', pin: '0000', room: 'main', items: [{ text: '문장', src: 'ko', tgt: 'en' }] }) },
  }).content);
  eq('배치도 PIN 검증', badpin.error, 'bad_pin');
  // 공백 정리·빈 항목 건너뛰기
  const skip = JSON.parse(sb2.doPost({
    postData: { contents: JSON.stringify({ action: 'translate', pin: '15015', room: 'main', items: [
      { text: '  앞뒤   공백이   있는 문장  ', src: 'ko', tgt: 'en' }, { text: '' }, { text: '둘째 문장', src: 'ko', tgt: 'en' },
    ] }) },
  }).content);
  eq('빈 항목은 건너뛰고 2개 처리', skip.count, 2);
  eq('공백 정리 후 원문', skip.results[0].ko, '앞뒤 공백이 있는 문장');
  // 기존 단건 형식은 그대로 동작하고 fetchAll 을 쓰지 않는다
  sb2.__calls.fetchAll.length = 0;
  sb2.__setFetch(() => sb2.__openaiOk('Single works.'));
  const single = JSON.parse(sb2.doPost({
    postData: { contents: JSON.stringify({ action: 'translate', pin: '15015', room: 'main', src: 'ko', tgt: 'en', text: '단건 문장입니다' }) },
  }).content);
  eq('기존 단건 형식 하위 호환 ok', [single.ok, single.out, single.engine], [true, 'Single works.', 'openai']);
  eq('단건은 fetchAll 미사용', sb2.__calls.fetchAll.length, 0);
}

/* ------------------------------------------------------------------ */
console.log('\n' + '='.repeat(50));
console.log(`${passed} passed, ${failed} failed`);
if (failed) { console.log('Failures: ' + failures.join(' | ')); process.exit(1); }
