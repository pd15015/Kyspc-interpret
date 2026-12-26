# KYSPC 실시간 통역 (KYSPC Live Interpretation)

예배 때 나오는 말씀을 **실시간 자막 + 음성**으로 통역해 주는 웹앱입니다. 두 방향을 모두 지원합니다.

- **🇰🇷 한→영** (기본): 한국어 말씀 → 영어 자막·영어 음성 (외국인 성도용)
- **🇺🇸 영→한**: 영어 말씀(영어 설교·강사·찬양 안내) → 한국어 자막·한국어 음성

성도는 QR 코드만 찍으면 자기 폰에서 바로 볼 수 있고, 앱 설치나 로그인이 필요 없습니다.

- 성도용 화면: `index.html` — `https://pd15015.github.io/Kyspc-interpret/?room=main`
- 방송실 화면(기본, **AI 음성인식+번역**, 2026-12-20부터): `host.html` — `https://pd15015.github.io/Kyspc-interpret/host.html`
- **폰 원격 리모컨**(ON / Pause / OFF, 2026-12-26): `remote.html` — `https://pd15015.github.io/Kyspc-interpret/remote.html` (PIN `15015`)
- 방송실 AI 음성인식+번역 (같은 화면, 예전 주소): `host-ai.html` — `https://pd15015.github.io/Kyspc-interpret/host-ai.html`
- 방송실 안정 버전(용어보정): `host-stable.html` — `https://pd15015.github.io/Kyspc-interpret/host-stable.html`
- 이전 v5.5 (크롬 음성인식+번역, 보관용): `host-v55.html` — `https://pd15015.github.io/Kyspc-interpret/host-v55.html`

## 구성

| 단계 | 사용하는 것 | 비용 |
|---|---|---|
| 음성 인식 | 기본 `host.html`: OpenAI `gpt-4o-mini-transcribe`(폴백 `whisper-1`) / `host-stable.html`·`host-v55.html`: 방송실 PC의 크롬 브라우저 (Google Web Speech) | AI 전사 사용량만큼 / Web Speech 무료 |
| 번역 | OpenAI `gpt-4o-mini` 설교 통역 → 실패 시 Google Apps Script `LanguageApp.translate` 자동 폴백 | 키 사용량만큼 / 폴백 무료 |
| 설교·성경 용어 보정 | OpenAI 프롬프트에 오늘 설교 용어를 엄격 적용 + 폴백에서는 내장 용어집·용어 보호 | — |
| 자막 전달 | Apps Script `CacheService` + 활성 방 0.8초 폴링(응답 시간 포함 주기) | 무료 |
| 화면 배포 | GitHub Pages (이 저장소) | 무료 |

## 번역 엔진 (v5 · OpenAI 설교 통역 + 무료 폴백 · 지연시간 단축)

- Apps Script Script Properties에 `OPENAI_API_KEY`가 있으면 **OpenAI `gpt-4o-mini`** 로 설교를 번역합니다(`temperature 0`, `max_tokens 300`). 시스템 프롬프트는 개신교 한↔영 교회 설교 실시간 통역사 역할을 주고, 한→영은 NIV/ESV 스타일의 자연스러운 구어 설교 영어, 영→한은 자연스러운 한국어 교회·설교 문체(존댓말)로 번역합니다. 음성 인식이 흔히 틀리는 동음·띄어쓰기(성령님, 구속=redemption, 성화=sanctification 등)를 설교 문맥으로 조용히 바로잡고, 오늘 설교 용어(`glossary`)를 엄격히 적용하며, 번역문만 출력합니다.
- 같은 방의 최근 확정 번역 2줄(각 140자 이내)을 문맥으로 함께 보내 대명사·주어가 자연스럽게 이어지게 합니다.
- v5(지연시간 단축): 시스템 프롬프트를 짧게 줄이고 `temperature 0`, 문맥 2줄, 오늘 설교 용어는 **이번 문장에 실제로 나온 것만** 프롬프트에 넣습니다. 방송실은 대기열이 밀리면 같은 방향 조각을 합쳐 한 번에 보내고, 성도 화면은 응답 시간을 포함한 0.8초 주기로 폴링합니다.
- v5.1(멈춤·누적 지연 방지): 방송실 번역 요청 타임아웃을 8초로 줄여 한 건이 늘어져 전체가 멈추지 않게 하고, 대기열 적체를 막도록 했습니다(대기열 상한은 v5.3에서 비상용 6000자로 완화). 크롬 음성 인식이 20초 넘게 결과를 주지 않거나 한 세션이 5분을 넘기면 자동으로 끊고 새 세션으로 다시 시작합니다(워치독). 성도 화면은 연결 실패가 이어지면 폴링 간격을 늘려 복구합니다. 백엔드는 `SpreadsheetApp`을 전혀 쓰지 않고 `CacheService` 방 상태(최근 60줄)만 읽고 씁니다.
- v5.2(중간 멈춤·통역 뭉침 수정): 크롬 음성 인식이 중간 결과를 새 인덱스로 처음부터 다시 보내거나 앞 단어를 고쳐 보내도, 내용이 이어지는 발화로 보고 이미 보낸 부분은 다시 보내지 않습니다(새로 늘어난 꼬리만 전송). 번역 큐는 try/finally 로 어떤 예외에도 멈추지 않고 이어서 처리하며, 인식기 재시작이 3번 연속 실패하거나 onstart 가 10초 넘게 오지 않으면 인식기 객체를 새로 만들어 복구합니다(재연결 중에는 상태 점이 노랑(conn)으로 바뀌고 자동 재시작 횟수를 표시).
- v5.3(실제 main 방 기록 진단 후 재설계 — 뭉침·스킵·토막 수정): 크롬은 같은 발화를 창(window) 단위로 겹쳐 보내고, 앞을 잘라 보내거나 줄였다 늘리며, 이전에 보낸 창을 다시 보내기도 합니다. 방송실 화면은 이제 인식 결과를 **단어 배열에 한 번만 누적**하고(`rstate.words`), 새 창을 최근 단어열과 **겹침 정렬**(`alignWords`/`mergeHypothesis`)해 **이미 보낸 단어는 절대 다시 보내지 않으며**, 창이 줄거나 바뀌어도 아직 안 보낸 말을 잃지 않습니다. 아주 짧은 조각('있느'·'솟는'·'읽')은 다음 창과 이어 붙여 단어 중간에서 잘리지 않게 하고(`heldWords`), 미완성 확정 토막은 잠시 기다립니다(`MIN_FINAL_CHARS`, `FINAL_GRACE_MS`). 말풍선은 문장 부호가 없어도 한국어 어미(~요·~다·~고·~며·~는데)와 어절 경계에서 빠름 기준 20~30자로 깔끔하게 끊어 보내고, 쉼·확정으로 한꺼번에 보낼 때도 최대 48자 조각으로 나눕니다(`splitWordsToChunks`). 대기열 병합은 **완전히 없앴고**(보낸 순서 그대로), 대기열 폐기는 480자 → **비상 상한 6000자**로 올려 평소에는 문장을 버리지 않습니다. 방송실 화면 헤더의 엔진 배지 옆 **버전 배지(`v5.3`)** 로 새로고침 후 새 코드가 떴는지 바로 확인할 수 있습니다.
- v5.4(지연 단축 · 병렬 배치 번역): v5.3에서 뭉침은 사라졌지만 잘게 나눈 20~30자 조각을 한 건씩 차례로(왕복 ~2.4초 ×건수) 보내면서 대기열이 밀리면 지연이 길어졌습니다. 이제 방송실 `pump()`는 ① 큐에 1건만 있으면 기존처럼 즉시 단건 전송(대기 0ms), ② 앞 요청이 도는 동안 **2~4건**이 쌓이면 문장을 합치지 않고 `items: [{text, src, tgt}, ...]` 배열로 **한 번의 POST**로 보냅니다. 서버(`Code.gs` v6)는 `UrlFetchApp.fetchAll`로 각 문장의 OpenAI 번역을 **동시에(병렬)** 실행하고 실패·용어 누락 항목만 무료 번역으로 폴백한 뒤, `LockService` 안에서 **원래 순서대로 각각 별도 줄(seq)** 로 저장합니다 → 한 줄로 뭉치지 않고, 순서가 뒤바뀌지 않으며, 4문장이 밀려도 `2.4초×4`가 아니라 **한 번의 왕복(~2.4초)** 으로 해소됩니다. 미완성 확정 토막 유예는 `FINAL_GRACE_MS` 1300→**550ms**, 짧은 조각 보류는 `HELD_GRACE_MS` **550ms**(기존 최대 1500ms+pause)로 줄여 쉼·어미 완성 뒤 불필요하게 기다리지 않습니다. 헤더 버전 배지 **`v5.4`**. 기존 단일 `{text, src, tgt}` POST 형식은 그대로 호환됩니다.
- v5.5(한국어 원문 중복 수정): 크롬 중간 인식이 `성`→`성경`, `질`→`질문들을`, `통`→`통해서`, `그`→`그런데`처럼 단어를 고쳐 보낼 때, 이미 보낸 말(`rstate.sentCount` 이전)만 고정하고 **아직 안 보낸 꼬리는 이어붙이지 않고 최신 인식 꼬리로 교체**합니다(`mergeHypothesis` 3a·3b). 한 음절 미완성 토막도 더 긴 단어의 앞부분으로 보고 맞추며(`wordNear`), 정렬은 똑같은 단어를 비슷한 단어보다 우선하는 가중 정렬(`wordScore`)로 `그런데`가 `그`에 덮이지 않게 합니다. 보류 조각을 확정할 때도 누적 열 꼬리와 겹치는 앞부분은 다시 붙이지 않습니다(`commitHeld`). 말하는 중 길이 기준으로 자를 때는 끝 단어를 항상 남기고, 그 단어가 아직 자라는 1음절 토막이면 앞 단어까지 2단어를 남겨 미완성 단어가 먼저 전송되지 않습니다(`takeChunkWords`). 이미 보낸 말 끝과 겹치는 창이 다시 와도 재전송하지 않습니다. 헤더 버전 배지 **`v5.5`**. 백엔드(`Code.gs`)는 변경 없습니다.
- OpenAI가 HTTP 200이 아니거나 빈 응답·예외·오늘 설교 용어 누락이면 **자동으로 기존 무료 번역(LanguageApp + 용어 보정)으로 폴백**합니다. 라이브 예배 통역이 멈추지 않습니다.
- 번역 응답에는 `engine: 'openai' | 'google'` 이 들어가고, 방송실 화면 상단 배지에 `OpenAI 설교 통역` 또는 `무료 번역` 이 표시됩니다(`?api=ping`의 `openaiConfigured`).
- `OPENAI_API_KEY` 값은 로그·응답에 남기지 않습니다. 키는 Apps Script **프로젝트 설정 → 스크립트 속성**에만 저장합니다.

## 백엔드 v7 (AI 음성인식+번역)

- `?api=ping` → `version: 'v7 (AI 음성인식+번역: audio/transcriptions 전사 후 설교 번역)'`, `sttModel: 'gpt-4o-mini-transcribe'`.
- `POST { action:'transcribe_and_translate', pin, room, audioBase64, mimeType, filename, src, tgt, glossary?, prevContext? }` → `{ ok, seq, src, tgt, ko, en, engine, sttModel, msStt, msTranslate, serverMs }` 또는 `{ ok:true, skipped:true, skipReason:'silence_or_hallucination' }`.
- 기존 `translate`(단건·items 배치)·`interim`·`clear`·`verify`는 그대로입니다.

## 안정 버전 (용어보정) — `host-stable.html`

2026-12-19에 v5.5와 비교해 보려고 별도 파일로 만든 방송실 화면입니다.

- `aa462e6`(성경·설교 용어 보정 추가)의 `host.html` 로직을 그대로 두고, 교회 로고(`assets/kyspc-logo.png`)와 헤더 배지 **안정 버전 (용어보정)** 만 더했습니다.
- `host-v55.html`(v5.5)과 같은 백엔드(`Code.gs` `/exec`, 지금 v7)를 그대로 씁니다. 예전 단일 `{text, src, tgt}` POST 형식이라 지금 서버에서도 그대로 호환됩니다.
- 방 이름 기본값은 `main` 그대로라 성도용 QR·주소(`index.html?room=main`)를 그대로 쓸 수 있습니다. 나란히 비교할 때는 방 이름만 `stabletest`처럼 바꿔 두 화면을 같은 성도 화면으로 볼 수 있습니다.
- 2026-12-20부터 기본 `host.html`은 AI 음성인식+번역 화면이고, `host-stable.html`·`index.html`·`Code.gs`는 바뀌지 않았습니다.

## AI 음성인식+번역 버전 — `host.html` (기본, 2026-12-20~) · `host-ai.html` (같은 화면)

2026-12-19에 실험용 `host-ai.html`로 만든 **OpenAI 음성 전사 + 번역** 방송실 화면을, 사용자가 12/20 주일에 고른 뒤 **기본 방송실 페이지 `host.html`로 교체**했습니다. `host-ai.html`은 예전 북마크용으로 같은 내용을 그대로 둡니다. 예전 크롬 음성인식 버전(v5.5)은 `host-v55.html`에 보관하며, 같은 백엔드 `/exec`(Apps Script **v7**)·같은 성도 화면(`index.html?room=...`)을 씁니다. **성도용 QR 주소(`index.html?room=main`)는 바뀌지 않았습니다.**

- 헤더에 눈에 띄는 **`AI 음성인식+번역`** 배지가 붙습니다.
- **무음은 서버로 보내지 않습니다**: `MediaRecorder` + Web Audio `AnalyserNode` 레벨 감지(VAD)로 실제 말소리가 있는 구간만 녹음합니다. 화면의 **마이크 입력 레벨** 막대와 `말씀 감지 중` / `조용함 · 대기 중` 표시로 상태를 볼 수 있습니다.
- 말소리가 **빠름 0.5초 / 보통 0.8초(기본) / 여유 1.2초** 동안 멈추거나, 계속 말해 **최대 5초**에 닿으면 그 구간(`audio/webm`, opus)을 닫아 `action:'transcribe_and_translate'`로 보냅니다. 전송은 큐로 **직렬** 처리해 순서가 뒤섞이지 않고, 직전 2문장을 `prevContext`로 함께 보냅니다.
- 서버는 `https://api.openai.com/v1/audio/transcriptions`에 `model:'gpt-4o-mini-transcribe'`(오류 시 `whisper-1` 폴백), `language: ko|en`, 직전 문맥 + 오늘 설교 용어 + 성경/신학 용어 힌트 `prompt`로 전사한 뒤 기존 `gpt-4o-mini` 설교 번역(+ glossary + 문맥 + 무료 폴백)을 실행해 방에 저장합니다.
- **무음/환각 필터**: 빈 전사·구두점만 있는 경우·Whisper 계열의 무음 환각(`시청해주셔서 감사합니다`, `구독과 좋아요`, `MBC 뉴스`, `Thank you for watching`, `Thanks for watching`, `Bye.` 등)은 저장하지 않고 `{ ok:true, skipped:true, skipReason:'silence_or_hallucination' }`로 돌려줍니다.
- 직접 텍스트 입력 칸은 기존 `action:'translate'`를 그대로 씁니다. 오늘 설교 용어·한↔영 전환·방 비우기·성도 참여 QR은 `host.html`과 같습니다.
- `OPENAI_API_KEY`는 Script Properties에만 있고 브라우저로 내보내지 않습니다.

## 쓰는 방법

1. 방송실 PC에서 크롬으로 `host.html`을 엽니다.
2. PIN(기본 `15015`)을 넣고 들어갑니다.
3. 맨 위에서 방향을 고릅니다 — **🇰🇷 한→영**(기본) 또는 **🇺🇸 영→한**.
4. 화면의 QR을 성도들에게 보여 주거나, 예배 전에 스크린에 크게 띄웁니다.
5. **[▶ AI 통역 시작]** 을 누르고 크롬의 마이크 사용을 **허용**합니다. (Web Speech 버전 `host-stable.html`·`host-v55.html`은 **[통역 시작]**)
6. 성도는 QR을 찍고, 필요하면 상단의 **🔊 음성** 버튼을 눌러 이어폰으로 음성을 듣습니다.

믹서 연결 방법은 방송실 화면 아래 **🎚️ 교회 믹서 → PC 연결 방법**에 자세히 적혀 있습니다.

## AI 화면 사용 (`host.html` · `host-ai.html`)

1. 방송실 PC 크롬으로 `https://pd15015.github.io/Kyspc-interpret/host.html` (또는 예전 주소 `host-ai.html`)을 엽니다.
2. PIN(`15015`)을 넣고 들어갑니다.
3. **[▶ AI 통역 시작]** → 크롬의 마이크 사용을 허용합니다.
4. **마이크 입력 레벨** 막대가 말씀할 때 올라가고 `말씀 감지 중`으로 바뀌는지 봅니다. 조용하면 `조용함 · 대기 중`입니다.
5. 말이 멈추면(쉼 시간) 또는 최대 5초가 되면 그 구간을 AI로 보내 전사·번역합니다. 결과는 번역 기록에 `AI 전사 1.2초 · 번역 0.9초` 같은 시간과 함께 남습니다.

## 방향(한↔영) 바꾸기

`host.html` 위쪽의 **🇰🇷 한→영 / 🇺🇸 영→한** 버튼으로 바꿉니다. 고른 방향은 그 PC에 기억됩니다.

- **한→영**: 음성 인식 `ko-KR`. 끊어 읽기 기준은 초고속 12자·빠름 20자·보통 32자·여유 45자.
- **영→한**: 음성 인식 `en-US`. 영어는 글자가 길어서 초고속 24자·빠름 40자·보통 65자·여유 90자로 넓혔고, 끊을 때 단어 중간을 자르지 않고 쉼표·마침표나 단어 사이에서 끊습니다.
- **듣는 중에 바꾸면** 남은 말을 보낸 뒤 새 언어로 음성 인식을 다시 시작합니다. 수동 입력창도 그 방향으로 번역됩니다. 안내 줄에 지금 방향과 끊어 읽기 단계가 함께 나옵니다.
- **성도 화면**은 문장마다 서버가 보내는 번역 언어(`tgt`)를 보고 자막 언어와 음성(영어 `en-US` / 한국어 `ko-KR`)을 자동으로 바꿉니다. QR 주소(`index.html?room=main`)는 그대로입니다.
- 원문 토글은 방향에 따라 **한국어 원문 / 영어 원문**으로 이름이 바뀝니다.

## 끊어 읽기 속도 (방송실 · 5단계)

`host.html`의 **끊어 읽기 속도**에서 고릅니다. 고른 단계는 그 PC에 기억되고, 예전에 저장해 둔 값(빠름/보통/문장 끝)도 그대로 이어집니다.

| 단계 | 쉼(무음) | 한국어 | 영어 |
|---|---|---|---|
| ① 초고속 | 0.3초 | 12자 (최대 20자) | 24자 (최대 36자) |
| ② 빠름 (기본) | 0.5초 | 20자 (최대 30자) | 40자 (최대 55자) |
| ③ 보통 | 1.1초 | 32자 (최대 46자) | 65자 (최대 90자) |
| ④ 여유 | 1.6초 | 45자 (최대 64자) | 90자 (최대 120자) |
| ⑤ 문장 끝 | — | 크롬이 문장을 확정할 때까지 | 같음 |

자막이 너무 자주 끊기면 **보통·여유**로, 너무 늦게 나오면 **초고속·빠름**으로 두세요.

## 성도 화면 음성 속도

성도 폰에서 **Speed · 음성 속도**를 **0.7x ~ 1.6x** 사이에서 0.1x 단위로 맞춥니다. 슬라이더, `−` / `+` 버튼, 빠른 선택 **0.8x / 1.0x / 1.2x / 1.4x** 가 모두 같은 값을 쓰고, 버튼 위 배지에 지금 배속이 보입니다. 고른 값은 그 폰에 기억됩니다.

## 설교·성경 용어 보정 (ko → en)

`LanguageApp.translate` 가 설교 용어를 엉뚱하게 옮기는 것(예: `성화` → “sacred fire”, `구속` → “arrest”)을 막기 위해, 번역하기 전에 용어를 영어 표기로 바꿔 넣고 번역한 뒤 문장을 다듬습니다. **추가 비용은 없습니다(무료).**

- **내장 용어집**: 구속→redemption, 성화→sanctification, 칭의→justification, 언약→covenant, 은혜→grace, 성령/성령님→the Holy Spirit, 십자가→the cross, 부활→resurrection, 복음→the Gospel, 회개→repentance, 대속→atonement, 코이노스→Koinos, 영생장로교회→Young Saeng Korean Presbyterian Church, 직분(목사님→Pastor, 장로님→Elder, 권사님→Senior Deaconess, 집사님→Deacon, 성도님→the congregation), 성경 66권 권명·주요 인명·지명, 예배·교리 용어, 할렐루야/아멘/예수님/하나님/여호와 등.
- **STT 변형 보정**: `할렐 루야`→`할렐루야`, `예수 님`→`예수님`, `하나 님`→`하나님`, `하느님`→`하나님`, `성령 님`→`성령님`, `여 호와`→`여호와`, `빌리몬서`→`빌레몬서`, `데살로니가 후서`→`데살로니가후서` 등 흔히 틀리는 띄어쓰기·발음 변형을 바로잡습니다.
- **동작 방식**: 용어를 영어 표기로 미리 치환해 넣으면 `LanguageApp` 이 한국어 조사·어순을 살려 자연스러운 영어 문장으로 번역합니다(예: `오늘은 구속과 성화의 은혜를 나눕니다` → `오늘은 redemption과 sanctification의 grace를 나눕니다` → “Today, we share the grace of redemption and sanctification”). `1 Thessalonians` 처럼 **숫자로 시작하는 표기**는 번역기가 숫자를 떼어 놓지 않도록 토큰(`QXZ0QXZ`)으로 보호했다가 번역 뒤 되돌립니다. 마지막에 문장 첫 글자 대문자·관사 중복·복수형을 후보정합니다.
- **잘못된 보호 방지**: `은혜로운`·`성경적인`·`말씀하십니다`·`사랑합니다`·`교회당`처럼 다른 낱말이 되는 꼴은 보호하지 않고 원래 번역에 맡깁니다. `누가`(의문사)·`아가`(아기)·`유다 지파`처럼 다른 뜻과 겹치는 말은 용어로 넣지 않았습니다. `요한복음 3장 16절`처럼 **장·절 참조**는 원래 번역이 자연스러워 그대로 둡니다(장 뒤 일반 용어는 계속 보정). `성도님 여러분` 호격도 원래 번역(`Dear saints…`)에 맡깁니다.
- **오늘 설교 용어(방송실 입력)**: `host.html` 의 **📖 오늘 설교 용어** 접이식 패널에 한 줄에 하나씩 `한국어=English` 로 적습니다. 예: `딤낫 세라=Timnath-serah`, `길갈=Gilgal`. 입력값은 그 PC의 `localStorage`(`kh_glossary`)에 자동 저장되고, 한→영 요청마다 `glossary` 배열로 서버에 함께 보내집니다.
  - 구분자는 `=`, `->`, `→`, 탭을 받고 `#` 으로 시작하는 줄은 주석입니다. 최대 200개, 한국어 40자·영어 120자 이내.
  - 같은 한국어 항목은 **내장 용어보다 오늘의 용어가 우선**합니다(예: `성화=holiness`).
  - 패널의 배지에 적용 중인 개수가 보이고, 형식이 맞지 않는 줄이 있으면 ‘형식 확인 N줄’ 안내가 뜹니다.

## 설정

- **PIN 바꾸기**: Apps Script 프로젝트(`KYSPC 실시간 통역`)의 `Code.gs`에서 `changePin('새번호')`를 실행한 뒤, `host.html`의 PIN 입력창에 새 번호를 넣습니다. (스크립트 속성 `HOST_PIN`에 저장됩니다)
- **번역 서버 주소**: `index.html`과 `host.html` 상단의 `API_BASE` 값이 Apps Script 웹앱 주소입니다. 서버를 새로 배포하면 이 값을 바꿔 주세요.
- **끊어 읽기 속도**: `host.html`에서 고릅니다. 위의 [끊어 읽기 속도](#끊어-읽기-속도-방송실-5단계) 표를 보세요. **빠름**(기본)은 말이 0.5초 멈추거나 기준 글자를 넘으면 그 자리에서 끊어 바로 번역하고, **문장 끝**은 크롬이 문장을 확정할 때까지 기다립니다.
- **음성 속도**: 성도 화면 위쪽의 Speed 컨트롤(0.7x~1.6x)입니다. 어르신께는 0.8x, 빨리 읽어야 할 때는 1.4x가 편합니다.
- **방 이름**: 여러 예배를 동시에 통역할 때는 `host.html`에서 방 이름을 바꾸고, 그 방의 QR을 따로 띄우면 됩니다.

## 폰 원격 리모컨 (`remote.html`) — 2026-12-26 · `AI v2.2` · Code.gs v8.2

폰에서 방송실 PC(`host.html`)의 통역을 3단계로 조절합니다. PIN `15015`로 들어가며, 한 번 들어가면 그 폰에 기억됩니다. **방송실 PC에서 시작을 누르지 않아도, `host.html`이 열려 PIN이 풀려 있으면 폰에서 ON을 눌러 방송을 바로 시작할 수 있습니다.**

| 버튼 | `mode` | 방송실 PC 동작 |
|---|---|---|
| ▶️ **통역 켜기 / 재개 (ON)** — 방송실 PC가 대기 중이면 **방송 시작** | `on` | 듣기 시작 + OpenAI 전사·번역 |
| ⏸️ **일시정지 (Pause)** | `pause` | 대기 상태 — 마이크·녹음·전송을 즉시 멈춰 AI 호출 0원. ON을 누르면 즉시 재개 |
| ⏹️ **통역 끄기 (OFF)** | `off` | 방송 세션 종료 — 화면은 열린 채 `remote_state`를 계속 확인, ON을 누르면 다시 시작 |

- `host.html`·`host-ai.html`은 2.5초마다 `?api=remote_state&room=…&role=host&active=1|0` 를 물어 `mode`를 받습니다. `pause`/`off`면 mic·MediaRecorder·VAD·대기 중인 전송을 바로 멈추고(남은 조각도 버림 — OpenAI 호출 없음) 헤더에 `📱 원격 일시정지`/`📱 원격 OFF` 칩과 `⏸️ 폰에서 일시정지됨 (Pause)` / `⏹️ 폰에서 통역 꺼짐 (OFF)` 배너를 띄웁니다. `on`이 오면 스스로 재개합니다.
- **폰에서 방송 시작 (`AI v2.2`)**: 방송실 PC는 화면을 열고 PIN을 푼 뒤 **첫 성공 `remote_state` 폴링의 `updatedAt`을 기준선으로만 기억**합니다(지난 예배 때 남은 `mode:'on'` 때문에 화면을 열자마자 마이크가 켜지지 않음). 그 뒤 폰에서 ON을 누르면 `set_remote_state { mode:'on' }`이 `updatedAt`을 새 값으로 올리고, 방송실 PC는 그 `updatedAt`이 올라온 것을 보고 `startAi()`로 스스로 듣기 시작합니다. 마이크 권한 거부 등으로 실패하면 안내 문구를 띄우고 같은 `updatedAt`으로는 다시 시도하지 않으며, 폰에서 ON을 한 번 더 누르면 다시 시도합니다. 방송실 PC에서 직접 정지한 뒤에는 임의로 켜지 않습니다(폰에서 방송 시작을 누르면 새 `updatedAt`으로 시작).
- `remote.html`은 3초마다 `?api=remote_state`를 읽어 현재 상태(🟢 ON / ⏸️ Pause / ⏹️ OFF), 방송실 PC 연결(`hostLastSeen` 12초 이내), 마지막 변경 시각을 보여줍니다. `mode`가 이미 `on`이어도 방송실 PC가 아직 듣고 있지 않으면(`hostActive:false`) ON 버튼을 **▶️ 방송 시작**으로 열어 두고, 누르면 `set_remote_state { mode:'on' }`을 다시 보내 `updatedAt`을 올립니다. 성도용 QR 주소(`index.html?room=main`)와 `/exec` 주소는 그대로입니다.
- 백엔드 `Code.gs` v8.2는 그대로입니다 — `set_remote_state`는 `mode`가 이미 `on`이어도 `updatedAt`을 새로 기록합니다.
- 상태는 `CacheService`(6시간)에 두고 `PropertiesService`(`REMOTE_STATE_<room>`)에도 백업해 캐시가 비워져도 유지됩니다. 예전 `paused:true|false` 요청은 `pause`/`on`으로 받아들입니다.

## 서버 API (`Code.gs`)

- `GET  ?api=ping` → `{ ok, version, pairs: ['ko>en','en>ko'], glossaryTerms, openaiConfigured, engine }`
- `GET  ?api=remote_state&room=main[&role=host&active=1|0][&callback=fn]` → `{ ok, room, mode:'on'|'pause'|'off', paused, updatedAt, hostLastSeen, hostActive, hostOnline }` (`role=host`는 방송실 PC heartbeat, `callback`은 JSONP)
- `POST { action:'set_remote_state', pin, room, mode:'on'|'pause'|'off' }` (예전 `paused:true|false` 도 허용) → 갱신된 상태 객체
- `GET  ?api=poll&room=main&since=12` → `{ ok, latestSeq, lines, interim }` — 문장마다 `src`·`tgt`·`ko`·`en`
- `POST { action:'translate', pin, room, src, tgt, text, glossary? }` → `{ ok, seq, src, tgt, ko, en, glossaryHits, engine }`
- `POST { action:'translate', pin, room, items: [{ text, src, tgt | dir }, ...], glossary? }` (v6 병렬 배치) → `{ ok, count, results: [{ ok, seq, src, tgt, ko, en, engine }...], serverMs }` — 항목들을 `fetchAll`로 동시 번역하고 원래 순서대로 각각 별도 `seq`로 저장합니다. `dir`은 `'ko>en'`/`'en>ko'` 또는 `{src, tgt}` 이고, 생략하면 `src`·`tgt`(없으면 요청의 `src`·`tgt`)를 씁니다.
- `POST { action:'interim' | 'clear' | 'verify', pin, room }`
- `text` 대신 예전처럼 `ko` 필드로 보내면 한→영입니다. `ko` 칸에는 항상 한국어, `en` 칸에는 항상 영어가 들어갑니다.
- `glossary` 는 선택이며, `[{ko, en}]` 배열이나 `"한국어=English"` 줄 문자열을 받습니다(방송실 화면은 배열로 보냄). 한→영 번역에만 적용됩니다.

## 참고

- 음성 인식은 **크롬(Chrome)** 에서만 동작합니다. 이 탭을 최소화하면 인식이 끊길 수 있습니다.
- 동시 접속 20명 안팎까지는 구글 무료 한도로 충분합니다.
- 번역 기록은 서버 캐시에 최근 60문장·6시간만 남습니다.
