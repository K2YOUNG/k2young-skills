# herdr-fleet 단계별 안내

설치부터 에이전트 감시까지 순서대로 정리한 안내입니다. 단계마다 실행할 명령과 확인할 결과를 적었습니다. 이 안내를 대신 따라 하는 코딩 에이전트는 명령을 직접 실행하되, **(직접)** 표시가 있는 단계에서는 멈추고 사람에게 넘기세요.

## 1. 준비물 확인

모든 에이전트를 관리할 기기(보통 노트북)에서 확인합니다.

```sh
claude --version      # Claude Code
python3 --version     # 3.8 이상
hc --version          # Herdr 데스크톱 앱 CLI (herdr-core)
herdr --version       # 터미널용 herdr (앱만 쓰면 없어도 됨)
```

Claude Code, Python 3, 그리고 `hc`나 `herdr` 중 하나 이상이 필요합니다.

- Herdr가 없으면 https://herdr.dev 에서 설치합니다. **(직접)** 설치 명령은 실행 전에 내용을 확인하세요. 코딩 에이전트가 묻지 않고 네트워크 설치 스크립트를 실행하면 안 됩니다.
- 서버가 여러 대라면 데스크톱 앱(`hc`)이 더 간단합니다. 터미널 `herdr`를 쓰려면 ssh 브리지를 따로 설정해야 합니다(7b 단계).

## 2. 플러그인 설치

```sh
claude plugin marketplace add K2YOUNG/k2young-skills
claude plugin install k2young@k2young
```

**(직접)** Claude Code를 다시 시작해야 스킬이 로드됩니다.

## 3. 현재 상태 점검

Claude Code에서 `/k2young:herdr-fleet`을 입력하거나 "에이전트 상태 확인해줘"라고 말하면 됩니다. 스킬은 먼저 아무것도 바꾸지 않는 점검부터 실행합니다.

```sh
python3 <플러그인 경로>/skills/herdr-fleet/scripts/fleet.py doctor
```

마지막 줄을 보고 다음 단계를 정합니다.

| 출력 | 의미 |
|---|---|
| `BACKEND: hc` | Herdr 앱 엔진이 실행 중입니다. 4단계로 갑니다. |
| `BACKEND: herdr-bridge` | 터미널 herdr와 `topology.json`을 쓰고 있습니다. 4단계 후 7b로 갑니다. |
| `BACKEND: setup-needed` | 설치는 됐지만 실행 중이거나 설정된 것이 없습니다. 앱을 켜거나 7b를 봅니다. |
| `BACKEND: none` | Herdr부터 설치합니다(1단계). |

## 4. 권한 정책 작성

```sh
python3 <플러그인 경로>/skills/herdr-fleet/scripts/fleet.py policy
```

기본 정책 파일이 `~/.config/herdr-mgr/permission-policy.md`로 복사됩니다. **(직접)** 파일을 열어 `<PROJECT_DIR>`를 에이전트가 수정해도 되는 폴더로 바꾸세요. 이 정책에 따라 자동 승인할 권한 요청(파일 읽기, 프로젝트 안 수정 등)과 항상 사람에게 넘길 요청(`rm -rf`, `git push`, `sudo`, 프로젝트 밖 작업)이 나뉩니다.

## 5. 에이전트 목록 확인

```sh
python3 <플러그인 경로>/skills/herdr-fleet/scripts/hc-act.py ls
```

한 줄에 에이전트 하나씩 나옵니다. 주소(`t7`, 다른 기기는 `server1/t3`), 이름, 상태(`working`, `idle`, `blocked`, `done`), 종류 순서입니다. 이렇게 말해 볼 수 있습니다.

- "server1/t3 지금 뭐 하는지 읽어줘" → `hc-act.py read <대상>`
- "막혀 있는 에이전트 있어?" → `hc-act.py pending`
- "reviewer한테 테스트도 확인하라고 전해줘" → `hc-act.py send <대상> "<내용>"`

## 6. 감시 시작 (처음에는 dry run)

"에이전트 감시해줘"라고 하면 Claude가 Monitor 도구로 감시를 시작합니다. 확인이 필요한 일이 생길 때만 알려 줍니다.

| 출력 | 의미 |
|---|---|
| `BLOCKED` / `STILL BLOCKED` | 권한 요청에서 멈춘 에이전트가 있음 |
| `STALLED` | 오랫동안 working 상태인데 변화가 없음 |
| `ERROR`, `EXITED` | 오류가 났거나 종료됨 |
| `MACHINE`, `LINK` | 기기 연결이 끊기거나 돌아옴, 또는 네트워크가 바뀜 |

기본값인 **dryrun** 모드에서는 Claude가 막힌 요청을 읽고 정책에 따라 판단한 결과를 `~/.config/herdr-mgr/decisions.log`에 "WOULD-APPROVE" 또는 "WOULD-ESCALATE"로 남기고 알려 줍니다. 에이전트에는 아무것도 보내지 않습니다.

**(직접)** 한동안 `decisions.log`를 보고 판단이 맞다고 생각되면 "live로 바꿔줘"라고 말하세요. 그때부터 정책이 허용하는 요청은 자동 승인되고, 나머지는 사람의 결정을 기다립니다. 언제든 "dry run으로 돌려줘"라고 하면 됩니다.

Monitor 도구는 최대 30분 뒤 멈춥니다. 멈추면 감시를 다시 시작해 달라고 말하세요.

## 7a. 다른 기기 추가 (hc)

```sh
hc machine add <ssh 대상> --name server1 --install
hc machine ls
```

`<ssh 대상>`은 `ssh` 뒤에 입력하는 값입니다(`~/.ssh/config` 별칭이 가장 편함). 추가하면 그 기기의 에이전트가 `server1/t…`로 보입니다. 공용 계정이나 클러스터 노드는 `<플러그인 경로>/skills/herdr-fleet/references/hc-backend.md`를 참고하세요.

## 7b. 터미널 herdr + ssh (herdr 브리지)

`<플러그인 경로>/skills/herdr-fleet/references/herdr-bridge.md`를 따릅니다. 요약하면 에이전트 창마다 라벨을 붙이고, `herdr_sync.py init`을 실행하고, `~/.config/herdr-mgr/topology.json`에 에이전트를 적은 뒤 `herdr_sync.py status`로 확인합니다.

## 8. 감시 세션이 스스로 권한을 묻지 않게 하기

```sh
python3 <플러그인 경로>/skills/herdr-fleet/scripts/fleet.py provision
```

스크립트를 `~/.config/herdr-mgr/bin/`에 복사하고 `Bash(python3 /…/hc-act.py:*)` 같은 줄을 출력합니다. **(직접)** 이 줄들을 Claude Code 권한 허용 목록(`/permissions`)에 추가하세요. 그러면 감시 세션이 자기 명령 때문에 멈추지 않습니다. 플러그인을 업데이트할 때마다 `provision`을 다시 실행하세요.

## 에이전트 재시작

"server1/t3 재시작해줘"라고 하면 `hc-restart.sh`가 실행됩니다. idle 상태인 에이전트만 재시작합니다. `/exit`을 입력하고, 에이전트가 종료하며 출력한 재개 명령을 읽어서, 같은 대화를 이어 가는 새 터미널을 띄웁니다. 재시작 후 "이 폴더를 신뢰하시겠습니까?" 같은 첫 실행 질문이 뜨기도 합니다. **(직접)** 이 질문에는 직접 답하세요.

## 문제 해결

| 증상 | 해결 |
|---|---|
| `hc is not answering` | Herdr 앱이나 코어가 꺼져 있습니다. 앱을 열거나 `hc server start`를 실행하세요. |
| `unknown agent 'x'` | `hc-act.py ls`에 나온 주소나 이름을 그대로 쓰세요. |
| 에이전트 여러 개가 한꺼번에 사라짐 | 대개 Wi-Fi나 VPN이 바뀐 경우입니다. `hc machine ls`로 확인하세요. 다른 기기의 에이전트는 계속 실행 중입니다. |
| 재부팅 후 ssh가 비밀번호를 물음 | **(직접)** ssh 에이전트에 키를 다시 등록하세요(`ssh-add …`). |
| `WARN: Both backends look active` | 앱으로 옮겼는데 예전 herdr 미러 데몬이 아직 켜져 있습니다. 쓸 쪽을 정하고, 미러는 `herdr_sync.py uninstall`로 끕니다. |
