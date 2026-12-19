# AI Shift 2.3.0 · Windows 데스크톱

**시작**  [OpenCode Desktop 2.x](https://opencode.ai/desktop)와 [Python 3.10 이상](https://www.python.org/downloads/)이 필요합니다. Python 설치 시 Tk를 포함하세요. 소스 ZIP을 압축 해제하고 `Install-Desktop.cmd`를 실행하면 현재 사용자 폴더에 앱을 복사하고 바탕화면과 시작 메뉴에 **AI 작업 시작**, **AI 연결 설정**을 만듭니다. 설치 없이 시험하려면 `Start-Desktop.cmd`를 실행하세요. uv 관리형 Python도 검색합니다.

## 처음 한 번

1. **AI 연결 설정**의 **모델 선택**에서 사용할 구독과 무료 표시 모델을 선택하세요. **추천 선택**은 구독 서비스별 첫 모델과 무료 모델을 선택합니다. 계정, 초과 결제 설정, 데이터 처리 조건을 확인하고 동의해야 외부 모델을 저장할 수 있습니다. 모델명이 보이는 것만으로 로그인 성공이나 요금제 적용이 확인되지는 않습니다.
2. 구독이 없으면 건너뛸 수 있습니다. 로그인이 필요하면 **로그인 열기**에서 기존 OpenCode의 `/connect`를 사용하세요. 전용 창이 먼저 열리면 전용 창을 닫고 설정 바로가기에서 다시 시도하세요. 인증 완료 후 **다시 확인**을 누릅니다. [공급자별 공식 로그인 방법](https://opencode.ai/docs/providers/)
3. 로컬 서버가 없으면 **사용 안 함**을 선택하세요. 사용 시 신뢰하는 로컬 서버를 먼저 켜고 **다시 확인**을 누릅니다. 목록에서 마지막 순위로 쓸 모델을 하나 선택합니다.
4. **활성 상태 → OmniRoute 설치**를 누르면 [OmniRoute](https://github.com/cheaper-inference/OmniRoute) 3.8.55를 npm에서 사용자 전용 폴더에 설치합니다. Node.js 24 또는 26과 npm이 필요합니다. 설치를 건너뛰면 내장 연결을 사용합니다. 앱을 다시 열면 설치된 엔진이 자동으로 시작됩니다.
5. **적용하고 OpenCode 열기**를 누릅니다. 새 세션 아래에 **AI Shift** 프로젝트, **AI Shift Auto** 모델이 표시되어야 합니다. 첫 실행 때 기본 프로젝트가 보이면 입력창 아래 **프로젝트 선택 → 다른 프로젝트 → AI Shift**를 선택합니다. 목록에 없으면 `%LOCALAPPDATA%\AIShift\data\desktop\AI Shift` 폴더를 추가하세요. 제목 전용 모델은 채팅에 쓰지 않습니다.

## 매일 쓰는 방법

**AI 작업 시작**을 열고 바로 요청을 적으세요. 한 번에 한 요청을 처리하며 구독 → 무료 표시 모델 → 승인한 직접 API → 로컬 순으로 인계합니다. 각 작업자에게 현재 요청 텍스트만 전달합니다. 긴 작업은 먼저 ID가 표시됩니다. `/shift-result 작업ID`로 결과를 확인하세요. 입력창에 `/shift-`를 넣으면 명령 목록이 나타납니다.

| 목적 | 입력 |
| --- | --- |
| 연결 변경과 점검 | `/shift-settings` · `/shift-doctor` · `/shift-models` · `/shift-privacy` |
| 한 경로만 사용 | `/shift-sub 요청` · `/shift-free 요청` · `/shift-api 요청` · `/shift-safe 요청` |
| 작업 조회와 제어 | `/shift-status` · `/shift-pause ID` · `/shift-resume ID` · `/shift-cancel ID` |
| 두 모델의 독립 답변 | `/shift-check 주장을 검증해 줘` |
| 진행 상황 저장 | `/shift-save 쇼핑몰 로그인 수정 완료. 다음은 결제 화면 검사` |
| 메모 보기와 이어서 작업 | `/shift-memory 쇼핑몰` · `/shift-next 쇼핑몰 다음 테스트를 설계해 줘` |
| Gemini 웹 전달문 | `/shift-web 요청` · `/shift-packet ID` · `/shift-import 결과JSON` |

### 인계, 메모와 검증

- 전송 전 작업을 SQLite에 기록합니다. 같은 구독 공급자는 한도를 공유합니다. 한도 소진과 데스크톱의 인증 실패, 모델 목록 변경은 다음 승인 경로로 넘어갑니다. 일반적인 일시적 429는 대기하며 전송 여부가 불분명한 실패는 검토 상태로 남깁니다. **활성 상태 → 구독 초기화 시각 입력**에 직접 확인한 시각을 넣으면 사용 가능한 구독 중 초기화가 빠른 순으로 선택합니다. 남은 구독량을 추정하지 않습니다.
- **작업 인계**에서 목표, 진행 상황, 남은 작업과 검증 결과를 저장하세요. **Git 변경 목록**은 직접 지정한 신뢰하는 폴더의 파일명과 상태만 읽습니다. 저장 전에 내용을 검토하세요. 동명의 메모는 덮어씁니다. 외부 모델로 메모를 전달하려면 이번 실행의 메모 전송에 동의하고 `/shift-next`를 사용하세요. 자동 전환 도중에도 같은 요청과 메모 범위가 유지됩니다.
- `/shift-check`는 서로 다른 한도 그룹의 모델 두 개에 같은 질문을 순서대로 보냅니다. 로컬 모델이 있으면 두 초안을 로컬에서 검토·종합합니다. 없으면 두 답변을 표시합니다. 두 번째 모델을 사용할 수 없으면 대기하거나 확인이 필요합니다.
- Gemini 웹 전달문을 [Gemini](https://gemini.google.com/app)에 직접 입력합니다. PC를 끈 동안 실행하려면 지원되는 계정에서 [예약 작업](https://support.google.com/gemini/answer/16316416?hl=ko)을 등록하고 예약 여부를 확인하세요. 앱에서 예약을 대신 등록하거나 클라우드 결과를 자동 수집하지 않습니다. 결과 JSON은 직접 가져옵니다. 기존 터미널의 Drive 교환 방식도 유지됩니다.

### 무료 API와 비용

**OpenAI API**, **Claude API**, **Gemini API** 탭에서 제공자별 모델 ID와 PC 현지 종료 시각을 넣으세요. 키를 생략하면 조회 전용입니다. 앱에서 실시간 무료·유료 잔액, 조직과 적용 범위, 초과 과금 차단을 확인할 수 없습니다. 공급자에서 무료 적용과 무료분 소진 후 유료 사용 차단을 확인할 수 없는 경로는 조회 전용으로 두세요. 무료 혜택도 유료 잔액으로 넘어갈 수 있습니다. [OpenAI 크레딧](https://help.openai.com/en/articles/20001626-api-credits-benefit-for-eligible-chatgpt-subscriptions) · [OpenAI 선불 결제 지연](https://help.openai.com/en/articles/8264644-how-can-i-set-up-prepaid-billing) · [Claude 크레딧](https://support.claude.com/en/articles/17154008-monthly-api-credits-for-max-ultra-and-team-plans) · [Gemini 무료 등급](https://aistudio.google.com/docs/billing) · [Google AI 구독 혜택](https://aistudio.google.com/docs/google-ai-plans)

- 키는 전용 입력란에서만 입력합니다. 혜택과 공급자 차단을 모두 확인한 뒤 허용 횟수를 정합니다. 앱은 직접 API 키를 메모리에서만 사용합니다. 다음 실행 또는 설정을 다시 적용할 때 재입력이 필요합니다. 키를 생략하고 적용하면 이전 허용이 해제됩니다. `/shift-budget`에서 상태를 확인합니다.
- API는 종료 시각이 빠른 순으로 선택합니다. 공급자별 한 번에 하나만 실행하고 실패도 횟수에 포함합니다. 허용 횟수와 출력 토큰 제한은 비용 상한이나 무과금 보장이 아닙니다. 과금 정책이 바뀌면 즉시 허용을 해제하세요.
- OmniRoute는 임시 인증 정보와 루프백 전용 포트를 사용합니다. 구독·무료 모델 호출은 일회용 작업 ID로 기존 OpenCode 인증 경로에 연결하고 로컬 모델은 OpenAI 호환 연결로 실행합니다. 직접 API는 OmniRoute를 거치지 않습니다. 임의 콤보, 계정 순환, 외부 프록시, 자동 압축과 응답 캐시는 이 구성이 켜지 않습니다.
- AI Shift와 OpenCode 작업 기록은 PC에서 읽을 수 있는 형태로 저장됩니다. 전용 작업 폴더에 키, 비공개 저장소나 추가 플러그인을 넣지 마세요. `%LOCALAPPDATA%\AIShift\data\desktop`을 버전 관리 또는 공유 폴더에 넣지 마세요. 앱을 닫으면 자동 처리도 종료됩니다. 강제 종료된 작업은 검토 후 재개하세요.
