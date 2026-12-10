# KYSPC 실시간 통역 (KYSPC Live Interpretation)

교회 믹서에서 나오는 한국어 설교를 **영어 자막 + 영어 음성**으로 실시간 통역해 주는 웹앱입니다.
성도는 QR 코드만 찍으면 자기 폰에서 바로 볼 수 있고, 앱 설치나 로그인이 필요 없습니다.

- 성도용 화면: `index.html` — `https://pd15015.github.io/kyspc-interpret/?room=main`
- 방송실 화면: `host.html` — `https://pd15015.github.io/kyspc-interpret/host.html`

## 구성

| 단계 | 사용하는 것 | 비용 |
|---|---|---|
| 한국어 음성 인식 | 방송실 PC의 크롬 브라우저 (Google Web Speech) | 무료 |
| 한→영 번역 | Google Apps Script `LanguageApp.translate` | 무료 |
| 자막 전달 | Apps Script `CacheService` + 1.2초 폴링 | 무료 |
| 화면 배포 | GitHub Pages (이 저장소) | 무료 |

## 쓰는 방법

1. 방송실 PC에서 크롬으로 `host.html`을 엽니다.
2. PIN(기본 `15015`)을 넣고 들어갑니다.
3. 화면의 QR을 성도들에게 보여 주거나, 예배 전에 스크린에 크게 띄웁니다.
4. **[통역 시작]** 을 누르고 크롬의 마이크 사용을 **허용**합니다.
5. 성도는 QR을 찍고, 필요하면 상단의 **🔊 English Voice: ON** 을 눌러 이어폰으로 영어 음성을 듣습니다.

믹서 연결 방법은 방송실 화면 아래 **🎚️ 교회 믹서 → PC 연결 방법**에 자세히 적혀 있습니다.

## 설정

- **PIN 바꾸기**: Apps Script 프로젝트(`KYSPC 실시간 통역`)의 `Code.gs`에서 `changePin('새번호')`를 실행한 뒤, `host.html`의 PIN 입력창에 새 번호를 넣습니다. (스크립트 속성 `HOST_PIN`에 저장됩니다)
- **번역 서버 주소**: `index.html`과 `host.html` 상단의 `API_BASE` 값이 Apps Script 웹앱 주소입니다. 서버를 새로 배포하면 이 값을 바꿔 주세요.
- **방 이름**: 여러 예배를 동시에 통역할 때는 `host.html`에서 방 이름을 바꾸고, 그 방의 QR을 따로 띄우면 됩니다.

## 참고

- 음성 인식은 **크롬(Chrome)** 에서만 동작합니다. 이 탭을 최소화하면 인식이 끊길 수 있습니다.
- 동시 접속 20명 안팎까지는 구글 무료 한도로 충분합니다.
- 번역 기록은 서버 캐시에 최근 60문장·6시간만 남습니다.
