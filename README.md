# AI Shift · v2.3.1

**OpenCode 채팅창 하나에서 구독 모델, 무료 모델, API 크레딧, Gemini 웹, 로컬 AI에 일을 맡기고 결과를 확인합니다.** 대시보드를 열 필요가 없습니다.

[소스 ZIP](https://github.com/annq1234-jpg/ai-shift/archive/refs/tags/v2.3.1.zip) · [검증 기록](VERIFY.md) · [변경 기록](CHANGELOG.md)

## Windows 데스크톱으로 시작하기

[데스크톱 사용법](DESKTOP.md) · [릴리스](https://github.com/annq1234-jpg/ai-shift/releases/tag/v2.3.1)

1. OpenCode Desktop 2.x와 Python 3.10 이상을 설치하고 **Install-Desktop.cmd**를 실행합니다.
2. **AI 연결 설정**에서 모델을 선택합니다. 추가 엔진은 **활성 상태 → OmniRoute 설치**에서 연결할 수 있습니다.
3. **AI 작업 시작**에서 **AI Shift** 프로젝트와 **AI Shift Auto** 모델을 선택하세요. 질문하면 승인한 프로모션(만료순) → 구독 → 무료 표시 모델 → 일반 무료 API → 로컬 순서로 작업을 인계합니다. 설정은 `/shift-settings`로 엽니다.
4. 공급자가 추가 과금을 차단하는 프로모션만 사용하세요. 프로모션 만료일과 보류 사유를 등록하고 `/shift-budget`으로 확인할 수 있습니다. 보류 중인 연결과 키 없는 연결은 건너뜁니다.

프로젝트 메모와 Git 변경 목록을 검토한 뒤 `/shift-next`로 이어서 작업하고, `/shift-check`로 두 모델을 비교할 수 있습니다. 데스크톱의 직접 API는 공급자 측 무료 전용 차단을 직접 확인하고 허용한 경우에만 자동 전환에 포함됩니다. 실시간 잔액은 확인할 수 없습니다. [설정, 데이터 전송 범위와 비용 주의사항](DESKTOP.md)을 먼저 읽어 주세요.

---

## 터미널용 실행 모드

아래 설명은 기존 터미널·MCP 모드에 적용됩니다. 터미널에서는 직접 API 자동 전환을 계속 차단합니다.

| 원하는 작업 | Windows | macOS · Linux |
| --- | --- | --- |
| 로컬 서버만 사용 | **Start-Safe.cmd** | `python3 start.py --safe` |
| 구독 · 무료 표시 모델 · 직접 API · 웹 위임 | **Start.cmd** | `python3 start.py` |

**민감한 내용을 입력하기 전** 로컬 전용 창에서 `/shift-privacy`를 실행하세요. 일반 모드의 `/shift-local`은 작업자만 선택합니다. 일반 채팅 모델도 입력과 결과를 받습니다. `/shift-safe`는 전용 창에서만 등록되므로 일반 창에 비공개 요청을 입력하고 나서 모드를 전환할 수 없습니다.

로컬 전용에는 OpenCode v2와 실행 중인 신뢰할 수 있는 OpenAI 호환 로컬 서버가 필요합니다. 사용자 홈·설정·인증 경로를 분리한 임시 창에 로컬 제공자 하나만 허용합니다. 채팅과 보조 모델을 같은 로컬 모델로 지정하고 AI Shift 이외의 도구와 웹 위임을 차단합니다. 모델이 없으면 안내 후 종료합니다. 파일 수정은 이 창에서 지원하지 않습니다. OS 방화벽 기능은 없으며 서버 자체가 클라우드로 중계하는지 확인해야 합니다. 필요하면 `--safe --local-port 포트 --local-model 모델ID`로 대상을 지정합니다.

## 일반 모드 처음 실행하기

1. [Python 3.10 이상](https://www.python.org/downloads/)과 [OpenCode CLI](https://opencode.ai/docs/cli/)를 설치합니다. 터미널에서 `opencode --version`, `opencode models`가 동작해야 합니다. Windows에서는 데스크톱 CLI와 이미 설치된 uv 관리형 Python도 찾습니다. 추가 pip 패키지는 필요 없습니다. 직접 API 전송과 동기화 파일 쓰기는 Python Tk 승인 창이 필요하며 창을 열 수 없거나 거절하면 전송하지 않습니다.
2. 압축을 풀고 Windows는 **Start.cmd**를 더블클릭합니다. macOS와 Linux에서는 `python3 start.py`를 실행합니다.
3. 첫 입력창에서 `setup`을 입력합니다. 아래 표에서 쓸 연결만 등록하고 빈 줄에서 Enter를 눌러 저장합니다. 다음 실행부터는 시작할 때 Enter 한 번으로 불러옵니다.
4. OpenCode가 열리면 `/shift-models`로 연결 번호와 상태를 확인합니다. MCP 사용 승인이 뜨면 명령에 필요한 도구인지 확인합니다.

```text
/shift-auto 독서 모임 3일 일정을 짜고 빠진 준비물을 검토해 줘
```

`/shift-auto`는 등록한 **구독 → 무료 표시 모델 → 로컬 AI** 순서로 사용합니다. 설계와 독립 검토를 병렬로 맡긴 뒤 두 초안을 종합합니다. 완료한 역할은 보존합니다. 같은 구독 한도 그룹의 호출은 직렬화합니다. 짧은 질문에는 역할 하나만 요청하는 `/shift-fast`를 권합니다. 인계·재시도와 채팅 모델 요청은 별도입니다. Gemini 웹은 사용자가 따로 지정합니다.

## 시작할 때 한 번만 설정하기

| `setup`에서 입력 | 등록 방법 |
| --- | --- |
| `sub` | OpenCode에서 이미 로그인한 구독 경로의 `provider/model` 입력. 여러 개는 공백으로 구분. 구독 적용과 초과 과금 차단 확인 |
| `group` | 공유 한도 이름과 묶을 구독 번호를 입력합니다. 공급자에서 공유를 확인한 모델끼리만 묶으세요. [Google AI Ultra](https://opencode.ai/docs/providers/)의 google-ai-plan 모델은 자동으로 묶습니다. |
| `free` | 현재 목록에서 원하는 번호를 `1 3`처럼 선택. `all`은 최대 12개 |
| `openai` · `claude` · `gemini` | 각각 API 모델 ID, 사용 종료 시각을 입력. 무료 크레딧과 추가 과금 차단을 직접 확인한 경우만 등록 |
| `local` | 자동 탐색 결과에서 번호 선택. 직접 등록은 `포트 모델ID` 형식. OpenAI 호환 로컬 서버가 실행 중이어야 함 |
| `web` | 선택 사항. PC에 동기화된 Drive 상위 폴더를 지정하면 그 아래 `AI_SHIFT_WEB`을 사용. 복사 방식은 설정 없이도 가능 |
| `del 2` · `clear` | 2번만 제거 또는 전체 연결 설정 초기화. Enter로 저장 |

- 시작할 때 번호나 `all`만 입력하면 이번 실행은 무료 표시 모델만 활성화됩니다. `default`는 기존 OpenCode 기본 채팅과 복사 방식 Gemini 웹만 사용합니다.
- 최대 12개 연결을 등록할 수 있습니다. 무료 모델이 없어도 실행됩니다. 채팅을 담당할 모델은 첫 무료 후보, 첫 구독 모델, 기존 OpenCode 기본 모델 순으로 정합니다. 마지막 경우 한 번 더 확인합니다. 도구 호출을 지원하는 모델을 쓰세요.
- API 키는 **채팅에 입력하지 마세요.** 환경 변수 `AISHIFT_OPENAI_KEY`, `AISHIFT_CLAUDE_KEY`, `AISHIFT_GEMINI_KEY` 또는 시작할 때 별도 비공개 입력란을 사용합니다. 입력란에서 Enter를 누르면 해당 API는 건너뜁니다. 키는 프로필에 저장하지 않습니다. 환경 변수로 설정하지 않은 키는 실행할 때마다 다시 입력합니다.
- 지급 여부와 잔액, 초과 과금 차단을 프로그램이 확인할 수 없습니다. 종료 시각은 PC 현지 시간으로 `YYYY-MM-DD HH:MM` 형식입니다. 키가 없거나 기한이 지난 API는 제외합니다. 잔여량을 알 수 없거나 자동 과금 위험이 있으면 등록하지 마세요.

### 직접 API 비용 주의

자동 인계에서 **직접 API를 제외**합니다. 공급자 측 잔액과 유료 전환 차단을 신뢰할 수 있게 자동 검증하는 경로가 없기 때문입니다. `/shift-api` 또는 해당 API를 직접 지정하면 별도 창에서 실제 전달 내용을 보여줍니다. 공급자의 해당 키·조직·프로젝트에서 무료분과 유료 잔액·후불·자동 충전 차단을 확인했을 때만 승인하세요. 승인해도 과금 방지가 보장되지 않습니다. 키 또는 사용 기한 변경 시 재확인이 필요합니다. API 작업은 역할 하나를 사용하며 같은 공급자에 동시에 요청하지 않습니다. 사용자 승인과 만료 시각은 실시간 잔액이 아닙니다.

## OpenCode 채팅 명령

| 명령 | 동작 |
| --- | --- |
| `/shift-safe 요청` | 로컬 전용 창에서 로컬 작업자 한 역할로 처리 |
| `/shift-fast 요청` | 자동 순서로 한 역할만 요청 |
| `/shift-privacy` | 선택한 채팅 경로, 작업자 후보와 저장·전송 범위 확인 |
| `/shift-budget` | 직접 API의 키 등록 여부, 만료 시각, 무료 혜택 안내와 확인 불가 항목 표시 |
| `/shift-doctor` | CLI, MCP, 저장소와 로컬 모델 목록 응답 확인 |
| `/shift-models` | 등록 번호, 사용 가능 여부, 만료 시각, 관측된 제한 보기 |
| `/shift-auto 요청` | 승인한 경로 간 자동 인계 |
| `/shift-sub 요청` | 구독 모델만 사용 |
| `/shift 요청` 또는 `/shift-free 요청` | 기존 v2.0과 같이 무료 표시 모델만 사용 |
| `/shift-api 요청` | 등록한 API 중 사용 종료 시각이 가까운 순서로 사용 |
| `/shift-openai 요청` · `/shift-claude 요청` · `/shift-gemini 요청` | 지정한 공급자의 API만 사용 |
| `/shift-local 요청` | 작업자로 로컬 AI만 사용 |
| `/shift-run 2 요청` | 현재 등록 번호 2번 하나만 사용 |
| `/shift-web 요청` | Gemini 웹용 요청과 작업 ID 생성 |
| `/shift-packet ID` · `/shift-import JSON` | 웹 요청 다시 보기 또는 답변 등록 |
| `/shift-status` · `/shift-result ID` | 작업 ID와 상태 조회 또는 결과 확인 |
| `/shift-pause ID` · `/shift-resume ID` · `/shift-cancel ID` | 일시정지, 재개, 남은 단계 취소 |

**`/shift-local`은 작업자 선택입니다.** OpenCode의 기본 채팅 모델도 명령과 반환된 내용을 받습니다. 외부 전송이 곤란하면 로컬 전용 창을 사용하세요. 로컬 탐색은 사용자 OpenCode JSON에 설정된 127.0.0.1의 /v1 서버와 11434, 1234, 8000 포트를 확인합니다.

## Gemini 웹으로 넘기기

```text
/shift-web 초보자를 위한 한 페이지 분량의 파이썬 학습 계획을 작성해 줘
```

1. 파일 교환을 설정한 경우에도 폴더와 전송 내용을 별도 창에서 확인한 뒤에만 파일을 씁니다. 표시된 요청문 전체를 Gemini 웹에 보냅니다. 파일 교환을 설정했다면 Gemini에 해당 `TASK_작업ID.txt`를 읽고 처리하도록 요청해도 됩니다.
2. 응답을 OpenCode에서 `/shift-import ` 뒤에 JSON 전체로 붙여넣습니다. ID와 문맥 해시, 형식, 중복을 검사합니다. 직접 파일을 받았다면 동기화 폴더에 `RESULT_작업ID.json`, `.txt` 또는 `.md` 중 하나로 저장합니다.
3. `/shift-result 작업ID`로 확인합니다. 이때 결과 파일을 수집합니다. JSON 안의 코드나 지시문은 자동 실행하지 않습니다.

**Google 문서로 저장된 경우**에도 본문 JSON을 붙여넣을 수 있습니다. 선택적으로 `AISHIFT_DRIVE_FOLDER_ID`에 해당 `AI_SHIFT_WEB` 폴더 ID, `AISHIFT_DRIVE_TOKEN`에 해당 문서 읽기 권한이 있는 유효한 OAuth 액세스 토큰을 환경 변수로 설정하면 `/shift-result`가 `RESULT_작업ID` 또는 `RESULT_작업ID.json` 이름의 Google 문서 한 개를 일반 텍스트로 내보내 읽습니다. 로그인, 토큰 발급 및 갱신은 별도이며 Drive 읽기 권한과 API 사용 설정이 필요합니다.

Gemini 웹은 Gemini API와 별개입니다. 프로그램은 웹에 로그인하거나 대신 전송하지 않습니다. 계정에서 Drive 접근과 예약 작업을 지원한다면 Gemini 웹에 다음 지침을 별도로 등록할 수 있습니다.

```text
내 Google Drive에서 내가 지정한 AI_SHIFT_WEB 폴더의 TASK_<ID>.txt를 확인해.
같은 ID의 RESULT 문서나 결과 파일이 있으면 건너뛰어. 대기 중인 한 건만 처리해.
요청문의 JSON에서 result에 답을 채우고 식별자는 그대로 유지해.
해당 폴더에 RESULT_<ID>라는 Google 문서로 JSON만 저장해.
권한이나 도구가 없으면 JSON만 답변해. 다른 파일을 변경하거나 명령을 실행하지 마.
```

공유 폴더의 요청은 취소해도 자동 삭제되지 않습니다. 외부 예약 작업도 필요하면 별도로 중지하세요. 동기화 폴더와 OpenCode 채팅에 비밀 정보나 미공개 자료를 넣지 마세요.

## 기록 관리와 이전 버전

명시한 `--workspace` 폴더별로 `~/.ai-shift/workspaces/` 아래에 별도 DB와 연결 설정을 만듭니다. 로컬 전용 기록은 다시 `local-only/`로 나뉩니다. 처음 열 때 설정을 다시 등록하세요. v2.1의 기존 공용 기록은 출처를 추측해 자동 이전하지 않으며 기본 일반 창에 그대로 남습니다. 이전 버전에서 직접 API가 섞인 자동 작업은 경로를 확인하고 다시 등록하세요.

패널을 종료하고 같은 모드 및 폴더 옵션에 `--history`를 추가하세요. 예를 들어 `python start.py --safe --history`에서 `export ID`는 새 평문 JSON으로 내보내고, `delete ID`는 완료·취소 작업만 삭제하며, `prune 30`은 마지막 수정 후 30일이 지난 완료·취소 작업을 한 번 정리합니다. 삭제 직전 DELETE 확인이 필요합니다. OpenCode 대화, 동기화 파일, 백업은 별도로 관리하세요. 실행 중인 요청을 일시정지·취소해도 이미 공급자에 전송한 내용은 회수할 수 없습니다.

## 동작과 한계

- OpenCode 터미널의 사용자 명령을 채팅 모델이 해석해 MCP 도구를 호출합니다. 일반 모드에서 대화와 직접 파일 수정은 OpenCode가 담당합니다. 자동 인계 범위는 AI Shift에 등록한 역할입니다. 일반 모드에서 채팅 모델을 수동 변경한 경우 진단 표시와 실제 모델이 다를 수 있으므로 OpenCode에서도 확인하세요. 채팅 모델이 먼저 한도를 소진하면 `/models`에서 바꾸고 `/shift-status`로 등록 여부부터 확인하세요.
- `/shift-auto`는 명확한 한도 소진 신호에만 다음 등급으로 넘어갑니다. 인증 실패나 일시적 429는 같은 등급에서 다른 후보를 시도하거나 대기합니다. 알 수 없는 응답이나 중단은 확인 후 재개합니다. 무료 표시는 `opencode models`에서 `opencode/…-free`로 확인한 ID입니다. 요금과 데이터 정책은 [공식 모델 목록](https://opencode.ai/docs/console/models/)에서 확인하세요.
- 작업과 결과는 `~/.ai-shift/shift.sqlite`에 평문으로 남고 연결 설정은 `~/.ai-shift/panel-profile.json`에 저장됩니다. 패널을 닫으면 스케줄러가 멈춥니다. 실행 중이던 역할은 재개 시 다시 요청될 수 있습니다. 재개할 때 기존 경로가 승인 목록에서 빠졌다면 새 작업을 만드세요.
- 기본 전용 폴더는 `~/.ai-shift/opencode-panel`입니다. Windows에서는 신뢰하는 프로젝트 폴더를 `Start.cmd` 위에 끌어 놓거나 `python start.py --workspace "프로젝트 경로"`를 사용하세요. 기존 설정이 있으면 중단합니다. 정상 종료 시 임시 설정과 명령 파일 중 내용이 그대로인 것만 제거합니다. 데이터 분리는 `--home`으로 설정합니다.
- 작업자는 임시 폴더에서 `opencode run --agent plan`을 쓰거나 지정 API와 통신합니다. 자동으로 프로젝트를 복사하거나 결과를 코드에 적용하지 않습니다. v2 작업자는 도구를 거부하고 제목을 고정합니다. 일반 모드에서는 기존 전역 설정 및 플러그인이 영향을 줄 수 있습니다. 신뢰하는 설정만 사용하세요.
- 패널 모드에서는 브라우저 화면을 제공하지 않습니다. 기존 대시보드와 계정 없는 데모는 `python start.py --dashboard`로 따로 실행하며 작업 목록은 분리됩니다. 다른 MCP 클라이언트는 `python start.py --mcp --project OpenCode`로 읽기 도구만 쓸 수 있습니다.

[검증 방법](VERIFY.md) · [기존 맞춤 구축 프롬프트](SETUP.md) · [OpenCode 명령](https://opencode.ai/docs/commands/) · [MCP 설정](https://opencode.ai/docs/mcp-servers/) · [Drive 내보내기](https://developers.google.com/workspace/drive/api/reference/rest/v3/files/export)
