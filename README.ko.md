# 개인비서 설정

통화 녹음·Gmail·학교 메일·Canvas → Notion '할일' 데이터베이스. Claude 예약 작업 두 개가 돌린다: 통화는 7–23시 15분마다(**개인비서 통화 확인**), 메일·Canvas는 8·12·16·20시(**개인비서 메일·Canvas 수집**). PC와 Claude 앱이 꺼져 있으면 다음에 켤 때 실행된다.

```
삼성 폰 통화 녹음 ─(동기화 앱)→ 구글 드라이브 ─→ 이 PC(G:) ─ Whisper 전사 ─┐
Gmail · 학교 메일 ─(Claude 커넥터)──────────────────────────────────────────┼→ Claude가 할일 추출 → Notion
Canvas 캘린더 피드 ─────────────────────────────────────── 과제 마감 그대로 ─┘
```

## 1. Notion (5분)

1. Notion **Developer tools** → **Developer connections** → **New connection** → 이름 입력, 인증 방식 **API token** → **Create connection** → 토큰 복사.
2. Notion에 빈 페이지 `개인비서`를 만든다 → 오른쪽 위 `•••` → **연결** → `개인비서` 추가.
3. 이 폴더의 `.env.example`을 `.env`로 복사하고 `NOTION_TOKEN=` 뒤에 시크릿을 붙여 넣는다.
4. PowerShell에서:
   ```
   cd <이 폴더>
   .\run.ps1 setup-notion "<2번 페이지 URL>"
   ```
   → 페이지 안에 `할일` 데이터베이스(할일·완료·마감·출처·링크·메모)가 생긴다.

## 2. Canvas

canvas.harvard.edu → **Calendar** → 오른쪽 아래 **Calendar Feed** 링크 복사 → `.env`의 `CANVAS_ICS_URL=`에 붙여 넣기. 이 주소는 비밀번호처럼 다룬다.

## 3. 삼성 폰 통화 녹음

1. 전화 앱 → `⋮` → 설정 → **통화 녹음** → **자동 통화 녹음** 켜기. 미국 기종은 One UI 7 이상에서 녹음 시 상대에게 안내가 나간다. 자동 녹음 메뉴가 없으면 통화 중 녹음 버튼을 누른다.
2. 녹음 파일 위치 확인: 내 파일 → 내장 저장공간 → `Recordings` → `Call`.
3. 그 폴더를 구글 드라이브 `통화녹음` 폴더로 자동 업로드: Play 스토어의 폴더 동기화 앱(예: *Autosync for Google Drive*)으로 "폰 → 드라이브 한 방향 업로드"를 설정한다.

## 4. 이 PC

1. 시작 메뉴 → **Google Drive** 실행 → 로그인 (설치는 끝남).
2. 탐색기에서 `G:\My Drive\통화녹음`이 보이는지 확인. 경로가 다르면 `.env`의 `RECORDINGS_DIR`을 고친다.

## 5. 메일 커넥터

claude.ai → 설정 → **커넥터**에서 **Gmail**과 **Microsoft 365**(학교 메일)를 연결한다. 학교 계정은 Harvard 정책상 막힐 수 있다(미확인). 막히면 학교 메일은 빼고 돌아간다.

## 6. 확인

```
.\run.ps1 check
```
`"ready": true`가 나오면 끝. 바로 돌려 보려면 Claude 앱 → 예약 작업 → **개인비서 할일 수집** → 지금 실행.

## 참고

- 전사 정확도가 아쉬우면 `.env`의 `WHISPER_MODEL=medium` (느려짐). 한국어 통화가 대부분이면 `WHISPER_LANGUAGE=ko`.
- 처음 실행 때는 최근 3일 녹음만 처리한다 (`CALLS_FIRST_DAYS`).
- 할일 뽑는 규칙은 `CLAUDE.md`에 있다. 고치고 싶은 규칙이 있으면 거기를 고친다.
- WhatsApp은 개인 계정용 공식 API가 없어 넣지 않았다.
