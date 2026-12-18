# AI Shift

**AI 사용 한도에 걸려도 다음 모델이 하던 일을 이어가도록, PC에 작업 기록과 전환 기능을 구축하는 한국어 프롬프트입니다.**

[설치 프롬프트 복사하기](SETUP.md) · [검증 현황과 테스트 방법](VERIFY.md) · [변경 기록](CHANGELOG.md)

지금 공개하는 범위는 **프롬프트와 검증 가이드**입니다. 실제 설치와 코드 작성은 사용자가 선택한 코딩 AI가 담당합니다. 자동 전환은 환경별 검증이 필요합니다.

## 1분 안에 시작하기

1. [SETUP.md](SETUP.md)를 열고 코드 블록 오른쪽 위의 복사 버튼을 누릅니다.
2. PC에서 파일을 읽고 프로그램을 실행할 수 있는 Codex나 다른 코딩 AI에 붙여넣고 전송합니다.
3. 필요한 계정에 직접 로그인합니다. 어떤 서비스로 프로젝트 자료를 보낼지 확인하고 허용합니다.

처음에는 개인 자료가 없는 예제 폴더를 쓰세요. 설치가 끝나면 AI가 알려준 **AI 작업 시작** 바로가기를 열고 [첫 테스트](VERIFY.md)를 해보세요.

## 어떤 점이 편해지나요?

예를 들어 AI가 로그인 오류를 고치다가 테스트 직전에 한도가 끝났다고 해봅시다. 다음 AI는 바뀐 파일과 남은 테스트를 확인하고 검증부터 이어갑니다. 이런 인수인계가 가능하도록 작업 중간에 진행 상황을 PC에 저장하는 것이 목표입니다.

| 사용 환경 | 프롬프트가 요청하는 동작 |
| --- | --- |
| 구독이 여러 개 | 작업을 저장한 뒤 남은 구독 중 허용한 모델로 전환 |
| 구독 한 개, 로컬 AI 없음 | 진행 상황을 보관하고 한도가 회복되면 재개 |
| 무료 API 혜택 보유 | 추가 과금 차단이 확인된 경로만 사용자가 켜서 활용 |
| 로컬 AI도 보유 | 구독을 모두 소진하고 쓸 수 있는 무료 API가 없을 때 로컬로 인계 |
| Gemini 웹 사용 | Google Drive에 올린 작업을 Gemini 태스크에서 처리하고 결과를 가져오기 |

**Gemini 웹 활용 예시**  
Antigravity 사용량이 끝났을 때 Gemini 웹에 사용량이 남아 있다면, Drive로 필요한 자료를 전달해 테스트 코드 작성이나 자료 조사를 맡길 수 있습니다. 웹 태스크는 별도 작업으로 실행되며 계정에 따라 직접 시작해야 합니다.

## 사용 전 확인

- 모든 구독이 외부 코딩 도구 연결을 지원하지는 않습니다. 구독 로그인, API 크레딧, Gemini 웹의 사용 가능 여부를 각각 확인하세요.
- 무료 크레딧이 끝나면 유료 잔액이 차감될 수 있습니다. 차단 여부를 확인하기 전에는 API 옵션을 꺼두세요.
- 로그인 정보와 API 키는 채팅이나 GitHub에 올리지 마세요. 다른 AI로 전환할 때 코드와 대화 내용이 해당 서비스로 전달될 수 있습니다.
- 자동 재개에는 감시 프로그램이 실행 중이어야 합니다. PC가 꺼져 있던 경우 다음 실행 시 저장된 상태를 확인합니다.
- 이 저장소에는 하네스 실행 파일, 사용자 계정, 모델 가중치가 들어 있지 않습니다.

## 참고 자료

[OpenCode 공급자 연결](https://opencode.ai/docs/providers/) · [OpenCode 세션 API](https://opencode.ai/docs/build/api) · [Gemini 태스크](https://support.google.com/gemini/answer/17094507?hl=ko) · [OpenAI 혜택](https://help.openai.com/en/articles/20001626-api-credits-benefit-for-eligible-chatgpt-subscriptions) · [Claude 혜택](https://support.claude.com/en/articles/17154008-monthly-api-credits-for-max-ultra-and-team-plans) · [Google 혜택](https://aistudio.google.com/docs/google-ai-plans)
