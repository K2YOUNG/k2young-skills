# herdr-team 안내

Herdr 데스크톱 앱 안에 코딩 에이전트 팀을 상설로 만듭니다. 사람은 Claude Code 세션 하나, **헤드(head)** 와만 대화합니다. 헤드는 워커(Claude, Antigravity `agy`, Copilot, Codex)를 Herdr에서 자기 자식으로 띄우고, 일을 나눠 주고, 결과를 확인한 뒤 답합니다. 에이전트끼리는 서로 메시지를 주고받을 수 있습니다. Claude끼리는 Claude Code의 SendMessage, 나머지 조합은 스킬에 함께 들어 있는 작은 중계기 **hmsg**를 씁니다.

Windows, macOS, Linux 모두 됩니다. 컴퓨터 한 대로도, Herdr 앱이 연결된 여러 서버로도 꾸릴 수 있습니다.

## 설치

```sh
claude plugin marketplace add K2YOUNG/k2young-skills
claude plugin install k2young@k2young
```

**Herdr 앱**이 있어야 합니다(`hc`가 함께 깔립니다). Windows에서는 PowerShell에서
`powershell -c "irm https://releases.herdr.dev/app/install.ps1 | iex"`를 실행하고 앱을 한 번 엽니다. Python 3.8 이상이 필요하고, Windows에서는 Git for Windows도 필요합니다(Claude Code의 Bash 도구가 Git Bash에서 돕니다).

## 쓰는 법

Herdr 앱이 도는 컴퓨터의 Claude Code에서 "Herdr에 에이전트 팀 만들어 줘"라고 하거나 `/k2young:herdr-team`을 실행합니다. Claude가 설치 상태를 확인하고, 몇 가지(워커 구성, 이름, 작업 폴더)를 물은 뒤 `~/team.json`을 쓰고, 바뀔 내용을 먼저 보여 준 다음 설정합니다. 끝나면 **Team** 스페이스를 열고 헤드와 대화하면 됩니다.

처음에는 Claude Code가 에이전트마다 폴더를 신뢰할지 묻습니다(agy는 폴더마다 한 번). 각 탭에서 직접 답하세요. 어느 탭이 기다리는지는 헤드가 알려 줍니다.

## 일이 돌아가는 방식

1. 헤드에게 간단한 답보다 큰 일을 맡깁니다.
2. 헤드가 작업(`j3`)을 열고 방식을 정합니다. 워커들에게 나누기, 단계별로 넘기기, 둘이 따로 풀고 합치기, 토론, 만들고 검토하기, 자유 탐색 중 하나입니다. 누가 무엇을 하는지 먼저 알려 줍니다.
3. 워커는 결과 전체를 `<워커 폴더>/.team/results/j3/t1.md`에 쓰고 한 줄로 답합니다: `DONE j3/t1: …` 또는 `QUESTION j3/t1: …`.
4. 헤드가 결과를 읽고 확인한 뒤 답합니다.

대기 중인 일이 팀원 수보다 많은 독립 워커를 필요로 하고, 기다리거나 서브에이전트(Claude 워커의 Agent 도구나 workflow, agy의 /swarm)로도 감당할 수 없을 때만 헤드가 **임시 워커**(`tmp-agy-pc-1` 등)를 띄웁니다. 띄울 때 알려 줍니다. 과부하가 풀리면 헤드가 임시 워커를 없애고 대화도 지웁니다. 결과 파일은 남습니다. team.json의 `"temp": {"max": 3}`로 동시에 둘 수 있는 수를 정하고(기본 3), `"max": 0`이면 이 기능을 끕니다.

## 컴퓨터에서 바뀌는 것

- `~/.hmsg/` (hmsg, 실행용 파일, 우편함). Windows에서 `~/.local/bin`이 PATH에 있으면 거기에도 `hmsg` / `hmsg.cmd`를 둡니다.
- 설치된 도구마다 `~/.claude/CLAUDE.md`, `~/.gemini/GEMINI.md`, `~/.copilot/copilot-instructions.md`, `~/.codex/AGENTS.md`에 표시된 짧은 안내를 넣습니다. 각 파일은 날짜가 붙은 백업을 먼저 만듭니다.
- 헤드 폴더(기본 `~/team-head`)와 워커 폴더마다 `.team/` 폴더.
- Herdr 앱의 Team 스페이스와 숨은 `hmsg-relay` 터미널.

`team_setup.py uninstall ~/team.json`은 hmsg와 안내를 지우고 중계기를 멈춥니다. 폴더, 스페이스, 대화는 그대로 둡니다.

## 알아 둘 것

- 에이전트 사이의 메시지는 부탁이지 명령이 아닙니다. 안내와 hmsg가 모두 그렇게 표시하지만, 팀 안의 에이전트는 서로 무언가를 부탁할 수 있으니 비밀 정보는 공유 폴더에 두지 마세요.
- Claude와 agy 워커는 다시 시작해도 원래 대화를 이어 갑니다. Copilot과 Codex는 새 대화로 시작합니다.
- Remote Control(Claude 앱이나 휴대폰에서 헤드 열기)은 선택입니다: `"remote_control": true`.
- 채팅형 레이아웃 Chat Plus는 Windows에서 돌지 않습니다. 기본 Herdr 레이아웃은 됩니다.
- macOS에서는 처음부터 끝까지 시험했습니다. Windows 전용 경로는 단위 테스트만 있고 실제 Windows에서는 아직 돌려 보지 않았습니다. 깨지는 부분이 있으면 알려 주세요([references/windows.md](../../plugins/k2young/skills/herdr-team/references/windows.md)).
