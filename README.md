# AI Shift · v2.0.0

**OpenCode 채팅창에서 무료 모델 여러 개에 작업을 나눠 맡기고, 같은 창에서 결과를 받습니다.** 한 모델이 사용 한도에 걸리면 완료한 답변은 PC에 보관하고 남은 역할만 다른 모델로 넘깁니다.

[소스 ZIP 받기](https://github.com/annq1234-jpg/ai-shift/archive/refs/heads/main.zip) · [검증 범위](VERIFY.md) · [변경 기록](CHANGELOG.md)

## 처음 실행하기

1. [Python 3.10 이상](https://www.python.org/downloads/)과 [OpenCode CLI](https://opencode.ai/docs/cli/)를 설치합니다. 터미널에서 `opencode --version`과 `opencode models`가 동작해야 합니다. 별도 파이썬 패키지는 필요 없습니다.
2. ZIP을 풀고 Windows에서 **Start.cmd**를 더블클릭합니다. macOS와 Linux에서는 압축을 푼 폴더에서 `python3 start.py`를 실행합니다.
3. 표시된 무료 후보의 요금과 데이터 정책을 확인하고 `1 2`처럼 번호를 입력합니다. `all`은 앞에서부터 최대 12개를 허용합니다. 맨 앞 모델이 OpenCode 채팅을 담당합니다. 도구 호출을 지원하는 모델을 먼저 고르세요.
4. OpenCode에서 아래 한 줄을 입력합니다. 처음에는 프로젝트 신뢰 여부와 MCP 도구 사용 승인을 확인하세요.

```text
/shift 독서 모임을 위한 3일짜리 프로그램을 설계하고 빠진 준비물이 있는지 검토해 줘
```

설계와 독립 검토를 병렬로 시작합니다. 두 초안이 준비되면 한 모델이 종합합니다. 모델이 하나면 같은 모델에 여러 요청이 갑니다. 여러 모델을 허용해도 한 작업을 나누면 호출 수가 늘어납니다.

| OpenCode 명령 | 할 일 |
| --- | --- |
| `/shift 요청 내용` | 새 병렬 작업을 등록하고 결과 기다리기 |
| `/shift-status` | 이전 작업 ID와 진행 상태 보기 |
| `/shift-result 작업ID` | 최종 답변이나 현재 상태 다시 받기 |
| `/shift-models` | 허용한 후보와 관측된 제한 보기 |
| `/shift-resume 작업ID` | 중단된 작업을 이번에 고른 모델로 재개하기 |

**기본 실행은 OpenCode 터미널 화면(TUI)입니다.** 웹 브라우저를 열 필요가 없습니다. 평소 대화와 파일 수정은 OpenCode에서 하세요. `/shift`는 채팅 모델이 MCP 도구를 호출하는 사용자 명령입니다. 등록되면 별도 작업자가 실행합니다. 원래 채팅 모델의 한도가 먼저 끝나거나 도구 호출에 실패하면 `/models`에서 다른 무료 모델을 선택하고 `/shift-status`로 등록 여부부터 확인하세요.

## 내 프로젝트에서 쓰기

기본 실행은 사용자 홈의 `.ai-shift/opencode-panel`을 전용 작업 폴더로 씁니다. Windows에서는 신뢰하는 프로젝트 폴더를 `Start.cmd` 위에 끌어 놓을 수도 있습니다. 다른 환경에서는 다음처럼 실행합니다.

```sh
python3 start.py --workspace "/path/to/my-project"
```

프로젝트 모드는 `.opencode/opencode.json`과 `.opencode/commands/shift*.md`를 임시 생성합니다. 기존 프로젝트 설정이나 같은 이름의 명령이 있으면 중단합니다. 정상 종료 때 새 파일 중 내용이 그대로인 것만 지웁니다. 강제 종료 후에는 남은 파일을 확인하세요. 로컬 경로가 담긴 설정을 커밋하지 마세요.

`/shift`의 작업자는 임시 폴더에서 `opencode run --agent plan`으로 요청문을 처리합니다. 코드를 검토하려면 공유해도 되는 부분만 요청에 넣으세요. 작업자는 프로젝트를 자동 복사하거나 답변을 코드에 자동 적용하지 않습니다. 파일을 바꾸려면 종합안을 검토한 뒤 기본 OpenCode 창에서 변경을 지시하세요. 기존 전역 설정과 플러그인은 여전히 영향을 줄 수 있습니다. 별도 보안 샌드박스를 제공하지 않습니다.

## 한도와 비용

- 패널에서는 `opencode models` 결과 중 `opencode/…-free` 형태로 표시되고 사용자가 고른 ID만 작업자 후보로 씁니다. 호출 직전 목록에 남았는지 다시 확인합니다. 후보가 없으면 중단합니다. 다른 유료 ID나 API로 자동 전환하지 않습니다.
- 모델 이름은 청구액 보증이 아닙니다. 제공 기간, 데이터 보관 및 학습 조건을 [공식 모델 목록](https://opencode.ai/docs/console/models/)에서 확인하세요. 민감한 코드나 키는 입력하지 마세요. 세션의 직접 모델 선택, 전역 설정과 하위 에이전트는 사용자가 관리합니다.
- 명확한 소진 응답이면 다음 후보를 사용합니다. 일시적 429는 대기하고 같은 등급의 다른 후보가 있으면 시도합니다. 제한이 풀리는 시각을 모르면 대기 시간을 늘리며 재시도합니다. 인식하지 못한 응답과 불확실한 중단은 검토 상태로 둡니다. 제공자의 실제 잔여량이나 결제 잔액은 조회하지 않습니다.
- 요청, 역할별 완료 결과, 시도 횟수, 제한 기록은 `~/.ai-shift/shift.sqlite`에 평문으로 저장합니다. 실행 중인 역할은 재시작 시 확인 후 다시 요청합니다. 생성 도중의 토큰이나 다른 앱의 대화 세션은 복원하지 않습니다. 재시도는 추가 사용량을 소모할 수 있습니다.
- 패널을 종료하면 작업 스케줄러도 멈춥니다. 상태는 다음 실행에서 확인하세요. OpenCode 패널 기록은 같은 데이터 폴더에서 공유됩니다. 프로젝트별로 분리하려면 `--home`에 다른 데이터 폴더를 지정하세요.

## 선택 기능

구독, API, 로컬 모델, Gemini 웹 수동 인계를 따로 쓰려면 `python start.py --dashboard`를 실행합니다. OpenCode 없이 **계정 없이 데모**를 눌러 한도 전환을 체험할 수 있습니다. 패널을 이미 실행했다면 시작할 때 표시된 로컬 주소를 사용합니다.

| 방식 | 설정 |
| --- | --- |
| OpenCode 구독 | 공식 로그인 후 구독 적용이 확인된 `provider/model`만 등록 |
| API 크레딧 | 추가 과금 차단을 직접 확인하고 환경 변수 `AISHIFT_OPENAI_KEY`, `AISHIFT_CLAUDE_KEY`, `AISHIFT_GEMINI_KEY` 중 해당 키와 사용 종료 시각 설정 |
| 로컬 AI | OpenAI 호환 서버의 모델 ID와 포트 입력. 자동 탐색 포트는 11434, 1234, 8000 |
| Gemini 웹 | 인계 요청을 복사해 Gemini에 전송하고 JSON 답변을 붙여넣거나 텍스트 파일로 가져오기 |

대시보드 작업만 명시적으로 추가한 경로를 무료 표시 모델 → 구독 → 만료 임박 API → 로컬 순으로 사용합니다. 일시 제한이나 인증 오류만으로 다음 등급으로 내리지 않습니다. API는 기본 꺼짐입니다. 무료 크레딧 지급 여부와 추가 과금 차단 여부는 계정마다 다릅니다. Drive 자동 동기화, Google 문서 직접 읽기, 예약 실행은 포함하지 않습니다.

다른 MCP 클라이언트에서는 `python start.py --mcp --project OpenCode`를 stdio 서버로 등록하면 지정 프로젝트의 `list_tasks`와 `get_task_result`만 사용할 수 있습니다. 답변에 포함된 명령은 실행하기 전에 검토하세요.

## 개발 및 검증

```sh
python -m unittest discover -s tests -v
```

리눅스에서 모의 OpenCode로 명령 전달과 전환을 확인했습니다. 실제 무료 모델, Windows, macOS와의 호환성은 [검증 현황](VERIFY.md)을 확인하세요. 이전 [맞춤 구축 프롬프트](SETUP.md)는 별도 자료입니다. v2 실행에는 필요 없습니다.

[OpenCode 명령](https://opencode.ai/docs/commands/) · [MCP 설정](https://opencode.ai/docs/mcp-servers/) · [CLI 사용법](https://opencode.ai/docs/cli/commands/)
