#!/usr/bin/env node
/* eslint-disable no-console */
/**
 * 설교·성경 용어 보정 단위 테스트 (Node.js)
 *
 * work/kyspc-interpret-backend/Code.gs 를 Apps Script 전역을 흉내 낸 vm 안에서 불러와
 * 내장 용어집·STT 보정·용어 보호(영어 치환 + 숫자 시작 토큰)·후보정·custom 용어·
 * translateText_ 흐름을 검사한다.
 *
 * 실행:
 *   node tests/glossary.test.js [Code.gs 경로]
 *   (경로를 생략하면 ../../kyspc-interpret-backend/Code.gs, ../Code.gs 순서로 찾는다)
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

function loadCode() {
  const file = findCodeGs();
  const code = fs.readFileSync(file, 'utf8');
  const calls = { translate: [] };
  let nextTranslation = '';
  const sandbox = {
    PropertiesService: { getScriptProperties: () => ({ getProperty: () => null, setProperty: () => {} }) },
    CacheService: { getScriptCache: () => ({ get: () => null, put: () => {}, remove: () => {} }) },
    LockService: { getScriptLock: () => ({ tryLock: () => true, releaseLock: () => {} }) },
    ContentService: { createTextOutput: (t) => t, MimeType: { JSON: 'json' } },
    LanguageApp: {
      translate: (text, src, tgt) => {
        calls.translate.push({ text, src, tgt });
        return typeof nextTranslation === 'function' ? nextTranslation(text, src, tgt) : nextTranslation;
      },
    },
    Logger: { log: () => {} },
  };
  vm.createContext(sandbox);
  vm.runInContext(code, sandbox, { filename: file });
  sandbox.__calls = calls;
  sandbox.__setTranslation = (v) => { nextTranslation = v; };
  return sandbox;
}

const sandbox = loadCode();
const {
  BUILTIN_GLOSSARY, STT_FIXES, buildGlossary_, parseCustomGlossary_, applySttFixes_,
  protectTerms_, restoreTerms_, translateText_,
} = sandbox;

let passed = 0;
let failed = 0;
const failures = [];
function ok(name, cond, extra) {
  if (cond) { passed++; console.log('PASS  ' + name); }
  else {
    failed++;
    failures.push(name);
    console.log('FAIL  ' + name + (extra ? '  ' + extra : ''));
  }
}
function eq(name, got, want) {
  ok(name, JSON.stringify(got) === JSON.stringify(want),
     'got=' + JSON.stringify(got) + ' want=' + JSON.stringify(want));
}

function tokenized(text, custom) {
  return protectTerms_(applySttFixes_(text), buildGlossary_(custom));
}
function usedNames(p) { return p.used.map((x) => x[1]); }

/* ------------------------------------------------------------------ */
console.log('==== 1. 브리프 지정 내장 용어 ====');
const briefTerms = {
  '구속': 'redemption',
  '성화': 'sanctification',
  '칭의': 'justification',
  '언약': 'covenant',
  '은혜': 'grace',
  '성령': 'the Holy Spirit',
  '성령님': 'the Holy Spirit',
  '십자가': 'the cross',
  '부활': 'resurrection',
  '복음': 'the Gospel',
  '회개': 'repentance',
  '대속': 'atonement',
  '코이노스': 'Koinos',
  '영생장로교회': 'Young Saeng Korean Presbyterian Church',
  '목사님': 'Pastor',
  '장로님': 'Elder',
  '권사님': 'Senior Deaconess',
  '집사님': 'Deacon',
  '성도님': 'the congregation',
  '여호수아': 'Joshua',
  '갈렙': 'Caleb',
  '모세': 'Moses',
  '다윗': 'David',
  '바울': 'Paul',
  '베드로': 'Peter',
  '아브라함': 'Abraham',
  '할렐루야': 'Hallelujah',
  '아멘': 'Amen',
  '예수님': 'Jesus',
  '하나님': 'God',
  '여호와': 'the LORD',
};
for (const [ko, en] of Object.entries(briefTerms)) {
  const p = tokenized(ko + '을');
  ok(`내장 용어 ${ko} → ${en}`, p.hits === 1 && p.text === en + '을' &&
     p.used.length === 1 && p.used[0][0] === ko && p.used[0][1] === en,
     'got=' + JSON.stringify(p));
}

/* ------------------------------------------------------------------ */
console.log('\n==== 2. 용어집 무결성 ====');
ok('내장 용어 250개 이상', BUILTIN_GLOSSARY.length >= 250, 'n=' + BUILTIN_GLOSSARY.length);
const dupMap = {};
let dupBad = 0;
for (const [ko, en] of BUILTIN_GLOSSARY) {
  if (!ko || !en) dupBad++;
  if (dupMap[ko] !== undefined && dupMap[ko] !== en) dupBad++;
  dupMap[ko] = en;
}
ok('빈 항목 없음 · 중복 용어는 같은 표기', dupBad === 0, 'bad=' + dupBad);
ok('모든 성경 권명 포함', ['창세기', '출애굽기', '시편', '이사야', '마태복음', '요한복음',
  '로마서', '고린도전서', '데살로니가후서', '빌레몬서', '요한계시록'].every((k) => dupMap[k]));
ok('인명 표기', dupMap['빌레몬서'] === 'Philemon' && dupMap['여호수아'] === 'Joshua' &&
   dupMap['바울'] === 'Paul' && dupMap['갈렙'] === 'Caleb');
ok('영생장로교회 표기', dupMap['영생장로교회'] === 'Young Saeng Korean Presbyterian Church');
ok('예수님의 이름으로(문구) 우선', tokenized('예수님의 이름으로 기도합니다').used[0][1] === 'in the name of Jesus');
ok('사도행전은 the book of Acts', dupMap['사도행전'] === 'the book of Acts');

/* ------------------------------------------------------------------ */
console.log('\n==== 3. STT 변형 보정 ====');
eq('할렐 루야 → 할렐루야', applySttFixes_('할렐 루야'), '할렐루야');
eq('할렐루 야 → 할렐루야', applySttFixes_('할렐루 야'), '할렐루야');
eq('예수 님 → 예수님', applySttFixes_('예수 님의 이름으로'), '예수님의 이름으로');
eq('하나 님 → 하나님', applySttFixes_('하나 님께서'), '하나님께서');
eq('하느님 → 하나님', applySttFixes_('하느님께 감사'), '하나님께 감사');
eq('성령 님 → 성령님', applySttFixes_('성령 님이'), '성령님이');
eq('여 호와 → 여호와', applySttFixes_('여 호와께서'), '여호와께서');
eq('빌리몬서 → 빌레몬서', applySttFixes_('빌리몬서를 읽습니다'), '빌레몬서를 읽습니다');
eq('데살로니가 후서 → 데살로니가후서', applySttFixes_('데살로니가 후서를'), '데살로니가후서를');
eq('아맨(낱말) → 아멘', applySttFixes_('주여 아맨'), '주여 아멘');
eq('아맨입니다(낱말 아님)는 그대로', applySttFixes_('아맨입니다'), '아맨입니다');
{
  const p = tokenized('할렐 루야, 예수 님의 이름으로 아멘');
  eq('STT 보정 뒤 용어 치환', p.text, 'Hallelujah, in the name of Jesus Amen');
  eq('STT 보정 뒤 영어 용어', usedNames(p), ['Hallelujah', 'in the name of Jesus', 'Amen']);
}

/* ------------------------------------------------------------------ */
console.log('\n==== 4. 용어 보호 · 조사 유지 · 긴 용어 우선 ====');
{
  const p = tokenized('오늘은 구속과 성화와 칭의의 은혜를 나눕니다.');
  eq('문장 속 용어 치환', p.text, '오늘은 redemption과 sanctification와 justification의 grace를 나눕니다.');
  eq('문장 속 영어', usedNames(p), ['redemption', 'sanctification', 'justification', 'grace']);
  eq('보정 횟수', p.hits, 4);
  eq('숫자 없는 표기는 토큰 없이 바로 치환', p.terms, []);
}
{
  const p = tokenized('여호수아와 갈렙이 언약을 붙들었습니다.');
  eq('여호수아·갈렙·언약', usedNames(p), ['Joshua', 'Caleb', 'covenant']);
  eq('조사는 용어 밖에 남는다', p.text, 'Joshua와 Caleb이 covenant을 붙들었습니다.');
}
{
  const p = tokenized('성령님께서 성도님들에게 십자가의 복음과 부활을 증거하십니다.');
  eq('성령님(성령보다 긴 용어)', usedNames(p),
    ['the Holy Spirit', 'the congregation', 'the cross', 'the Gospel', 'resurrection']);
  eq('성령님께서 → 치환+께서', p.text,
    'the Holy Spirit께서 the congregation들에게 the cross의 the Gospel과 resurrection을 증거하십니다.');
}
{
  const p = tokenized('사도행전에서 사도 바울과 사도들의 사역을 봅니다');
  eq('사도행전 > 사도, 사도 바울 > 사도(단독 제외)', usedNames(p),
    ['the book of Acts', 'the Apostle Paul', 'ministry']);
}
{
  const p = tokenized('빌립보서와 빌립보와 빌립이 함께 나옵니다');
  eq('빌립보서·빌립보·빌립', usedNames(p), ['Philippians', 'Philippi', 'Philip']);
  eq('빌립보서 치환', p.text, 'Philippians와 Philippi와 Philip이 함께 나옵니다');
}
{
  const p = tokenized('사무엘상과 열왕기 상과 역대 하를 읽습니다');
  eq('숫자로 시작하는 권명은 토큰으로 보호', p.text, 'QXZ0QXZ과 QXZ1QXZ과 QXZ2QXZ를 읽습니다');
  eq('토큰에 담긴 영어 표기', p.terms, ['1 Samuel', '1 Kings', '2 Chronicles']);
}
{
  eq('장·절 참조는 원래 번역에 맡긴다', tokenized('요한복음 3장 16절을 읽습니다').hits, 0);
  const p = tokenized('오늘은 신명기 34장 딤낫 세라 말씀이고 다음은 길갈입니다', '딤낫 세라=Timnath-serah\n길갈=Gilgal');
  eq('참조 뒤 일반 용어는 보정', usedNames(p), ['Timnath-serah', 'Gilgal']);
  eq('신명기는 참조라 치환하지 않는다', p.text, '오늘은 신명기 34장 Timnath-serah 말씀이고 다음은 Gilgal입니다');
}
{
  const p = tokenized('성도님 여러분, 은혜 받으세요.');
  ok('호격 성도님 여러분은 원래 번역에 맡긴다', p.text.indexOf('성도님 여러분') === 0, p.text);
  eq('호격 속 다른 용어는 보정', usedNames(p), ['grace']);
}

/* ------------------------------------------------------------------ */
console.log('\n==== 5. 잘못 보호하면 안 되는 말 ====');
ok('은혜로운은 치환하지 않는다', tokenized('은혜로운 말씀이 임했습니다').hits === 0);
ok('성경적인은 치환하지 않는다', tokenized('성경적인 가르침').hits === 0);
ok('말씀하십니다는 치환하지 않는다', tokenized('말씀하십니다').hits === 0);
ok('사랑합니다는 치환하지 않는다', tokenized('사랑합니다').hits === 0);
ok('교회당은 치환하지 않는다', tokenized('교회당 건축').hits === 0);
ok('누가는 Luke가 아니다', usedNames(tokenized('누가 예수님을 믿습니까')).indexOf('Luke') < 0);
ok('아가야는 Song of Songs가 아니다', tokenized('아가야').hits === 0);
ok('유다 지파는 치환하지 않는다', tokenized('유다 지파').hits === 0);
ok('말씀 단독은 내장 용어에서 제외(원래 번역)', !dupMap['말씀']);

/* ------------------------------------------------------------------ */
console.log('\n==== 6. 오늘의 용어(custom glossary) ====');
{
  const parsed = parseCustomGlossary_('딤낫 세라=Timnath-serah\n길갈=Gilgal');
  eq('문자열 줄 파싱', parsed, [['딤낫 세라', 'Timnath-serah'], ['길갈', 'Gilgal']]);
  eq('-> 구분자', parseCustomGlossary_('아벨->Abel'), [['아벨', 'Abel']]);
  eq('→ 구분자', parseCustomGlossary_('아벨→Abel'), [['아벨', 'Abel']]);
  eq('탭 구분자', parseCustomGlossary_('아벨\tAbel'), [['아벨', 'Abel']]);
  eq('# 주석·잘못된 줄 무시', parseCustomGlossary_('# 메모\n딤낫 세라=Timnath-serah\n형식없음'), [['딤낫 세라', 'Timnath-serah']]);
  eq('객체 배열', parseCustomGlossary_([{ ko: '딤낫 세라', en: 'Timnath-serah' }]), [['딤낫 세라', 'Timnath-serah']]);
  eq('빈 값·긴 값 거부', parseCustomGlossary_('=X\nA=\n' + '가'.repeat(41) + '=X').length, 0);
  ok('내부 토큰 문자열 거부', parseCustomGlossary_('악어=QXZ0QXZ').length === 0);
  const many = Array.from({ length: 260 }, (_, i) => `용어${i}=Term${i}`).join('\n');
  eq('최대 200개', parseCustomGlossary_(many).length, 200);
}
{
  const p = tokenized('오늘은 딤낫 세라와 길갈을 기억합니다', '딤낫 세라=Timnath-serah\n길갈=Gilgal');
  eq('custom 용어 치환', p.text, '오늘은 Timnath-serah와 Gilgal을 기억합니다');
  eq('custom 용어 영어', usedNames(p), ['Timnath-serah', 'Gilgal']);
}
{
  const p = tokenized('오늘은 성화의 은혜를 나눕니다', '성화=holiness');
  eq('custom이 내장을 덮어쓴다', usedNames(p), ['holiness', 'grace']);
  eq('custom 덮어쓴 결과', p.text, '오늘은 holiness의 grace를 나눕니다');
}
{
  const p = tokenized('오늘은 없는말 은혜를 나눕니다', '없는말=missing word');
  eq('custom 새 낱말', usedNames(p), ['missing word', 'grace']);
}
{
  const p = tokenized('오늘은 딤낫 세라를 읽습니다', '딤낫 세라=1 Test');
  eq('숫자로 시작하는 custom 표기도 토큰 보호', p.text, '오늘은 QXZ0QXZ를 읽습니다');
  eq('custom 토큰 표기', p.terms, ['1 Test']);
}
{
  const g = buildGlossary_('딤낫 세라=Timnath-serah');
  ok('customCount', g.customCount === 1, 'customCount=' + g.customCount);
  ok('정렬: 긴 용어가 먼저', g.pairs.every((x, i) => i === 0 || g.pairs[i - 1][0].length >= x[0].length));
}

/* ------------------------------------------------------------------ */
console.log('\n==== 7. 후보정(restoreTerms_) ====');
eq('토큰 복원', restoreTerms_('I am reading QXZ0QXZ, QXZ1QXZ, and QXZ2QXZ.',
  ['1 Thessalonians', 'Philemon', 'Revelation']),
  'I am reading 1 Thessalonians, Philemon, and Revelation.');
eq('소문자 토큰·띄어쓴 토큰도 복원', restoreTerms_('We receive qxz 0 qxz and QXZ1QXZ.',
  ['grace', 'peace']), 'We receive grace and peace.');
eq('관사 중복 정리', restoreTerms_('We walk the the cross of the the Gospel.', []),
  'We walk the cross of the Gospel.');
eq('관사 중복 정리(the + the)', restoreTerms_('We walk the QXZ0QXZ of QXZ1QXZ.', ['the cross', 'the Gospel']),
  'We walk the cross of the Gospel.');
eq('문장 첫머리 대문자', restoreTerms_('the Holy Spirit is with us.', []),
  'The Holy Spirit is with us.');
eq('문장 첫머리 대문자(관사 중복 뒤)', restoreTerms_('The the cross of the cross.', []),
  'The cross of the cross.');
eq('문장 중간 새 문장 대문자', restoreTerms_('in the name of Jesus. hallelujah, amen.', []),
  'In the name of Jesus. Hallelujah, amen.');
eq('복수 보정 crosss → crosses', restoreTerms_('He carried QXZ0QXZs.', ['the cross']), 'He carried the crosses.');
eq('복수 보정 Deaconesss → Deaconesses', restoreTerms_('QXZ0QXZs prayed.', ['Senior Deaconess']),
  'Senior Deaconesses prayed.');
eq('복수 보정 churchs → churches', restoreTerms_('The QXZ0QXZs gathered.', ['the church']),
  'The churches gathered.');
eq('복수 보정 saintss → saints', restoreTerms_('QXZ0QXZs rejoiced.', ['the saints']), 'The saints rejoiced.');
eq('남은 토큰 제거', restoreTerms_('Hello QXZ9QXZ world.', ['grace']), 'Hello world.');
eq('토큰 없으면 그대로', restoreTerms_('  Grace and peace.  ', []), 'Grace and peace.');
eq('문장 첫글자 대문자 유지', restoreTerms_('he gave QXZ0QXZ. then QXZ1QXZ came.', ['grace', 'peace']),
  'He gave grace. Then peace came.');
eq('문장부호 앞 공백 정리', restoreTerms_('Peace be with you , amen .', []), 'Peace be with you, amen.');

/* ------------------------------------------------------------------ */
console.log('\n==== 8. translateText_ 흐름 ====');
{
  sandbox.__calls.translate.length = 0;
  sandbox.__setTranslation('Today, we share grace, sanctification, and Joshua.');
  const t = translateText_('오늘은 은혜와 성화와 여호수아를 나눕니다.', 'ko', 'en');
  const call = sandbox.__calls.translate[0];
  eq('LanguageApp에 용어를 미리 치환해 보낸다', call && call.text,
     '오늘은 grace와 sanctification와 Joshua를 나눕니다.');
  eq('방향 ko→en', [call.src, call.tgt], ['ko', 'en']);
  eq('응답: 번역문', t.out, 'Today, we share grace, sanctification, and Joshua.');
  eq('원문 text 유지', t.text, '오늘은 은혜와 성화와 여호수아를 나눕니다.');
  eq('glossaryHits', t.glossaryHits, 3);
}
{
  sandbox.__calls.translate.length = 0;
  sandbox.__setTranslation('I am reading QXZ0QXZ, Philippians.');
  const t = translateText_('데살로니가전서와 빌립보서를 읽습니다.', 'ko', 'en');
  eq('숫자 시작 권명은 토큰으로 LanguageApp에 보낸다', sandbox.__calls.translate[0].text,
     'QXZ0QXZ와 Philippians를 읽습니다.');
  eq('토큰 복원된 결과', t.out, 'I am reading 1 Thessalonians, Philippians.');
  eq('glossaryHits(2)', t.glossaryHits, 2);
}
{
  sandbox.__calls.translate.length = 0;
  sandbox.__setTranslation('오늘은 QXZ0QXZ의 은혜가 있습니다.');
  const t = translateText_('Today is a day of grace.', 'en', 'ko');
  eq('en→ko는 원문 그대로 보낸다', sandbox.__calls.translate[0].text, 'Today is a day of grace.');
  eq('en→ko 결과 trim', t.out, '오늘은 QXZ0QXZ의 은혜가 있습니다.');
  eq('en→ko glossaryHits=0', t.glossaryHits, 0);
}
{
  sandbox.__calls.translate.length = 0;
  sandbox.__setTranslation('We remember Timnath-serah and Gilgal.');
  const t = translateText_('우리는 딤낫 세라와 길갈을 기억합니다.', 'ko', 'en', '딤낫 세라=Timnath-serah\n길갈=Gilgal');
  eq('custom 용어가 LanguageApp 입력으로', sandbox.__calls.translate[0].text,
     '우리는 Timnath-serah와 Gilgal을 기억합니다.');
  eq('custom 용어 복원 결과', t.out, 'We remember Timnath-serah and Gilgal.');
}
{
  sandbox.__calls.translate.length = 0;
  sandbox.__setTranslation('in the name of Jesus, hallelujah, amen.');
  const t = translateText_('예수님의 이름으로 할렐루야 아멘', 'ko', 'en');
  eq('후보정 문장 첫 글자 대문자', t.out, 'In the name of Jesus, hallelujah, amen.');
}

console.log('\n==============================================');
console.log(`RESULT: ${failed === 0 ? 'ALL PASS' : failed + ' FAIL'} (${passed} passed, ${failed} failed)`);
if (failed) console.log('FAILED: ' + failures.join(' | '));
process.exit(failed ? 1 : 0);
