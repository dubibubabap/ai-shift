# v2.3.1 검증 기록

- Windows에서 모의 공급자로 프로모션의 만료 순서와 구독 인계, 일반 무료 API 순서 유지, 사용 종료와 보류, 재시작 시 재승인, 권한 거부 시 중단을 검증했습니다.
- `python -X utf8 -m unittest discover -s tests -p test_promotion.py -v`로 새 검사를 재현합니다. 이 검사는 클라우드 잔액이나 계정별 청구 여부를 검증하지 않습니다.

# v2.3.0 검증 기록

- Windows x64, Python 3.13, OpenCode Desktop 2.6.4, Node.js 26, OmniRoute 3.8.55 환경에서 데스크톱 시작과 재실행, 모델 선택, 채팅 응답, 설정 호출, SQLite 기록 검사를 수행했습니다.
- 실제 구독 로그인 만료 응답과 무료 모델 공용 한도 응답을 확인했습니다. 대기 시각을 유지한 상태에서 일반 채팅이 구독 인증 실패 후 로컬로 인계되었고 계산 결과가 저장되었습니다. 구독 및 무료 모델의 정상 생성은 확인하지 못했습니다.
- 실제 OmniRoute와 모의 OpenCode 작업자, 실제 로컬 모델을 연결해 인증 오류와 한도 상태를 보존하는지 확인했습니다. 직접 API 과금, 무료 잔액 및 Gemini 클라우드 예약 실행은 시험하지 않았습니다.
- 재현하려면 `python -X utf8 -m unittest discover -s tests -v`와 `node --check aishift/ui/app.js`를 실행하세요. 데스크톱 테스트는 모의 공급자 응답과 임시 저장소를 사용하며 실제 인증을 요구하지 않습니다.
- 새 설치에서는 [데스크톱 사용법](DESKTOP.md) 순서로 시작한 후 `/shift-doctor`, `/shift-models`, `/shift-safe 7+8`과 `/shift-status`를 확인합니다.

# v2.2.0 검증 기록

## 개발 PC에서 확인한 내용

Windows x64 · Python 3.13.18 · OpenCode 2.6.4

- 오프라인 검사는 59건 중 57건 통과, POSIX 실행 파일이 필요한 기존 2건 건너뜀. 이식 가능한 별도 검사에서 모의 구독과 무료 모델 각각 실제 Python stdio MCP 프로세스까지 연결했다.
- 격리한 로컬 전용 설정으로 실제 OpenCode CLI에 로컬 모델 하나만 표시되는 것을 확인했다. 실제 로컬 모델이 명령 템플릿을 받아 submit_task, wait_task를 호출하고 산수 정답 5를 저장했다. privacy 호출과 웹 비활성 상태도 확인했다. 테스트는 TUI 키 입력 대신 run으로 명령 본문을 전달했다.
- 실제 OpenCode와 로컬 모의 구독 서버를 연결했다. 월 할당량 429가 발생하자 작업자가 도구 없이 한 번 요청한 후 실제 로컬 모델에 인계돼 저장까지 끝났다. 실제 구독 한도를 소진하지 않았다.
- 키 변경과 승인 거부, 동기화 파일 쓰기 거부, 한도 공유, 병렬 요청 직렬화, 로컬 전용 원격 차단, 작업 공간별 저장, 대기 중 재시작, 취소와 이전 결과 보존을 검사했다. 공급자와 UI 승인은 테스트 대역을 사용했다.
- 실계정 로그인과 결제, 실시간 무료 잔액, 실제 Drive OAuth 및 예약, 전역 플러그인 조합과 macOS는 이 결과에 포함되지 않는다. 로컬 서버 자체의 외부 연결은 이 프로젝트가 통제하지 않는다.

## 다시 검사하기

```sh
python -X utf8 -m unittest discover -s tests -v
node --check aishift/ui/app.js
```

Node는 대시보드 JS 구문 확인용이다. Python 표준 라이브러리 테스트는 외부 모델이나 실제 인증을 요구하지 않는다. [Actions](https://github.com/annq1234-jpg/ai-shift/actions)에서 커밋별 Windows 및 Ubuntu 검사 결과를 확인할 수 있다.

1. 로컬 서버와 OpenCode v2가 있다면 Start-Safe.cmd 또는 `python3 start.py --safe`로 실행한다. `/shift-privacy`에서 로컬 모델과 동기화 차단을 확인하고 `/shift-safe 2 더하기 3은?`을 요청한다.
2. `/shift-status`와 `/shift-result 작업ID`로 저장을 확인한다. 재시작 후 같은 모드와 폴더에서 조회한다.
3. 일반 모드에서는 `/shift-doctor`와 `/shift-budget`을 확인한다. 자동 인계에 직접 API가 포함되지 않는지 점검한다. 비용이 불명확한 경로를 등록하거나 호출하지 않는다.
4. 사용자 동의가 필요한 전송은 별도 창에서 취소해 전달되지 않는지 확인한다. 문제 보고에는 비밀 정보, 실제 작업 내용 및 개인 경로를 넣지 않는다.
