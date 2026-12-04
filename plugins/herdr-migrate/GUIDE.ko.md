# herdr-migrate 사용 안내 (Windows)

Claude Code, Codex, Antigravity(agy)를 각각 다른 창에서 쓰던 방식을 **Herdr 앱 창 하나**로 합칩니다.
에이전트마다 탭이 하나씩 생기고, 하던 대화를 그대로 이어서 엽니다.
Claude 탭이 지휘를 맡고, `/hybrid-agent-orchestrator`가 Codex·Agy 탭에 일을 나눠 줍니다.

## 준비물

- **Herdr 앱**: PowerShell에서 아래 한 줄 실행 후 앱을 한 번 열어 둡니다. (`hc`도 같이 설치됨)
  ```powershell
  powershell -c "irm https://releases.herdr.dev/app/install.ps1 | iex"
  ```
  - 터미널용 `herdr`와는 별개 프로그램입니다. 이미 깔려 있어도 문제없고, 이번 작업은 앱 기준입니다.
- **Python 3.8 이상**: `python --version` 또는 `py -3 --version`으로 확인
- **Git for Windows**: Claude Code가 Git Bash로 명령을 실행하므로 필요
- Claude Code, Codex CLI, agy CLI 중 쓰는 것

## 설치

```powershell
claude plugin marketplace add <받은 폴더 경로 또는 GitHub 주소>
claude plugin install herdr-migrate@herdr-migrate
```

## 실행

Claude Code에서 이렇게 말하면 됩니다.

> 내 에이전트들 Herdr 앱 하나로 옮겨줘

Claude가 아래 순서로 진행하고, 바꾸기 전에 매번 확인을 받습니다.

1. **점검(doctor)**: Herdr 앱·hc·각 CLI 설치 여부, 앱 창 연결, 지금 떠 있는 에이전트 확인
2. **세션 찾기(discover)**: 최근 2주간 Claude·Codex·agy 대화 목록
3. **계획(plan)**: 작업 폴더, 에이전트별로 이어갈 대화(또는 새로 시작/제외) 선택
4. **적용(apply)**: 먼저 실행할 명령만 보여 주고, 동의하면 공간과 탭 생성
5. **확인(verify)**: 탭마다 에이전트가 살아 있고 상태를 보고하는지 확인
6. **연결(snippet)**: `~/.claude/CLAUDE.md`에 메모 추가 → 오케스트레이터가 `hcroute.py`로 탭과 통신

## 알아 둘 점

- **옮길 대화는 원래 창에서 먼저 닫기**: 같은 대화를 두 곳에서 열면 기록이 둘로 갈라집니다. 열려 있으면 적용 단계에서 멈추고 알려 줍니다.
- **지금 Claude와 나누는 이 대화를 옮기고 싶다면**: Claude가 안내하는 대로 `/exit` 후 PowerShell에서 한 줄만 실행하면, Herdr의 Claude 탭에서 같은 대화가 이어집니다.
- **처음 실행 시 뜨는 확인 화면은 직접 답하기**: 폴더 신뢰, Codex 훅 검토, 업데이트 안내 등. Claude는 대신 누르지 않고 어느 탭인지만 알려 줍니다.
- **채팅형 화면(Chat Plus)은 아직 Windows 미지원**: 탭마다 터미널 화면으로 보입니다. 기능은 같고, 대화 기록을 채팅처럼 보여 주는 화면만 없습니다.
- **되돌리기**: "마이그레이션 되돌려줘" → Herdr 공간만 닫고, 대화 기록은 그대로 둡니다. 원래 앱에서 이어갈 명령도 알려 줍니다.

## 평소 쓰는 법

- Claude 탭에서 평소처럼 일을 시키면 됩니다. 글은 agy/Codex, 그림·페이지는 Codex, 코딩은 Claude가 맡는 식으로 오케스트레이터가 나눕니다.
- 탭 옆 상태 표시: 작업 중 / 대기 / **사람 필요(blocked)**. blocked면 그 탭에 들어가 답해 주세요.
