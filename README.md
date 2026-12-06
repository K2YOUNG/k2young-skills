# K2YOUNG's Claude Code skills

All my Claude Code skills in one plugin, `k2young`. Install it once and every skill is there,
called as `/k2young:<skill>`. When a skill changes or a new one is added, one update brings it in.

[한국어 안내는 아래에 있습니다.](#한국어)

## Install

```
claude plugin marketplace add K2YOUNG/k2young-skills
claude plugin install k2young@k2young
```

Restart Claude Code (or run `/reload-plugins`).

Or let your coding agent do it. Paste this into Claude Code:

```
Install the k2young plugin from the K2YOUNG/k2young-skills Claude Code marketplace for me (claude plugin marketplace add K2YOUNG/k2young-skills, then claude plugin install k2young@k2young), turn on auto-update for that marketplace if you can, and tell me when I need to restart.
```

## What's inside

| Skill | What it does | Docs |
|---|---|---|
| `/k2young:paper-similarity-graph` | Connected-Papers-style map of papers similar to one seed paper; Haiku reads the full papers. | [docs/paper-similarity-graph](docs/paper-similarity-graph) |
| `/k2young:hybrid-agent-orchestrator` | Routes work between Claude, Codex CLI, Antigravity (agy) and Herdr sessions by task type. | [docs/hybrid-agents](docs/hybrid-agents) |
| `/k2young:herdr-fleet` | Watch, message, approve, nudge and restart coding agents across machines in Herdr. | [docs/herdr-fleet](docs/herdr-fleet) |
| `/k2young:herdr-migrate` | Moves Claude Code, Codex and Antigravity into one Herdr app window. | [docs/herdr-migrate](docs/herdr-migrate) |
| `/k2young:herdr-team` | A permanent team in Herdr: one Claude head you talk to, Claude/agy/Copilot/Codex workers it starts and directs, and messaging between all of them (Windows, macOS, Linux). | [docs/herdr-team](docs/herdr-team) |
| `/k2young:ledger-to-notion` | Payment screenshots, receipts and card/bank exports into a Notion household ledger. | [docs/ledger-to-notion](docs/ledger-to-notion) |

You don't have to type the skill name: asking in your own words ("make a connected papers graph
for …") is enough. Skills cost nothing until one is used, so there is no per-skill install. To
remove them all: `claude plugin uninstall k2young@k2young`.

## Moving from an older install

Before 2.0 each skill was its own plugin, first in its own repo (`<name>@<name>` from
`K2YOUNG/<name>-plugin`, now archived), then in this marketplace (`<name>@k2young`, or the
`all@k2young` bundle). Those skills were called `/<plugin>:<skill>`; now they are `/k2young:<skill>`.

**You had `all@k2young` or `<name>@k2young`:** just update.

```
claude plugin marketplace update k2young
claude plugin update all@k2young        # or <name>@k2young for each one you have
```

Each old plugin is now an empty stub that installs `k2young`. At the next session start,
`k2young` removes the stubs and tells you to restart. If auto-update is on, this happens by itself.

**You had a standalone `<name>@<name>`:** install `k2young` as above. At the next session start
it uninstalls the old copy, removes the old marketplace if it was added from GitHub
(`K2YOUNG/<name>-plugin`; one added from a folder or URL is named in the note for you to remove),
and tells you to restart.

Nothing is lost: none of these skills keep settings tied to the old install. A skill you had
turned off comes back on inside `k2young`; the note says which. The cleanup runs at session start
and resume, for user-scope installs and the current project. A copy installed for another project
is cleaned up the next time you start Claude Code there.

## Stay up to date

Claude Code does not auto-update third-party marketplaces unless you turn it on.

- **Turn on auto-update (recommended):** in Claude Code run `/plugin`, open
  **Marketplaces**, choose **k2young**, and enable auto-update.
- **Or update by hand:**

  ```
  claude plugin marketplace update k2young
  claude plugin update k2young@k2young
  ```

  Then run `/reload-plugins` or restart Claude Code.

## For maintainers

- One plugin: `plugins/k2young/` (`.claude-plugin/plugin.json`, `skills/<skill>/`, `hooks/`).
  Per-skill docs are in `docs/<name>/`, tests in `tests/`.
- **Release:** change anything under `plugins/k2young/` and bump `version` in
  `plugins/k2young/.claude-plugin/plugin.json` in the same commit. Without a version bump, users
  do not receive the change.
- **Add a skill:** put it in `plugins/k2young/skills/<skill>/`, add a row to the table above (and
  the Korean one), and bump the version.
- `legacy/<name>/` are the 2.0.0 stubs of the old plugins: no skills, one dependency on `k2young`,
  so older installs update into it. Leave them in the marketplace until old installs are gone, and
  never bump them again. `plugins/k2young/hooks/migrate.sh` removes them, and old standalone
  installs, at session start (user scope and the current project only).
- Keep LF line endings (`.gitattributes`); the hook also strips CR before running, for Windows
  checkouts made with `core.autocrlf=true`.
  `claude plugin validate` warns that `${CLAUDE_PLUGIN_ROOT}` is unquoted in that hook command; it
  is quoted inside `$(…)`, so the warning is a false positive (tested with a path containing a space).
- Check with `claude plugin validate .` and `claude plugin validate plugins/k2young` before pushing.

---

## 한국어

제 Claude Code 스킬을 플러그인 하나(`k2young`)에 모았습니다. 한 번 설치하면 모든 스킬을 `/k2young:<스킬>`로 쓸 수 있고, 스킬이 바뀌거나 새로 추가되어도 업데이트 한 번이면 반영됩니다.

### 설치

```
claude plugin marketplace add K2YOUNG/k2young-skills
claude plugin install k2young@k2young
```

설치 후 Claude Code를 다시 시작하거나 `/reload-plugins`를 실행하세요.

### 들어 있는 스킬

| 스킬 | 하는 일 | 안내 |
|---|---|---|
| `/k2young:paper-similarity-graph` | 논문 한 편과 비슷한 논문들을 Connected Papers처럼 지도로 그립니다. Haiku가 본문을 읽습니다. | [docs/paper-similarity-graph](docs/paper-similarity-graph) |
| `/k2young:hybrid-agent-orchestrator` | 작업 종류에 따라 Claude, Codex CLI, Antigravity(agy), Herdr 세션에 일을 나눠 줍니다. | [docs/hybrid-agents](docs/hybrid-agents) |
| `/k2young:herdr-fleet` | 여러 서버의 코딩 에이전트를 Herdr에서 감시하고, 메시지를 보내고, 권한 요청을 처리하고, 재시작합니다. | [docs/herdr-fleet](docs/herdr-fleet) |
| `/k2young:herdr-migrate` | Claude Code, Codex, Antigravity를 Herdr 앱 창 하나로 옮깁니다. | [docs/herdr-migrate](docs/herdr-migrate) |
| `/k2young:herdr-team` | Herdr 안에 상설 에이전트 팀을 만듭니다. 대화 상대는 Claude 헤드 하나, 헤드가 Claude/agy/Copilot/Codex 워커를 띄우고 일을 나누며, 모든 에이전트가 서로 메시지를 주고받습니다(Windows, macOS, Linux). | [docs/herdr-team](docs/herdr-team) |
| `/k2young:ledger-to-notion` | 결제 스크린샷, 영수증, 카드·은행 내역을 Notion 가계부에 넣습니다. | [docs/ledger-to-notion](docs/ledger-to-notion) |

자세한 설정은 `docs/` 아래 각 폴더의 안내(GUIDE.ko.md)를 보세요. 스킬 이름을 몰라도 "이 논문으로 connected papers 그래프 만들어 줘"처럼 평소 말투로 요청하면 됩니다. 스킬은 쓰기 전까지 부담이 없어서 하나씩 설치하는 방식은 없습니다. 모두 지우려면 `claude plugin uninstall k2young@k2young`.

### 예전 설치에서 옮기기

2.0 전에는 스킬마다 플러그인이 따로 있었습니다. 처음엔 개별 저장소(`K2YOUNG/<이름>-plugin`, 지금은 보관됨)의 `<이름>@<이름>`, 그다음엔 이 마켓플레이스의 `<이름>@k2young`이나 `all@k2young` 번들이었습니다. 호출 이름도 `/<플러그인>:<스킬>`에서 `/k2young:<스킬>`로 바뀌었습니다.

**`all@k2young`이나 `<이름>@k2young`을 쓰던 경우:** 업데이트만 하면 됩니다.

```
claude plugin marketplace update k2young
claude plugin update all@k2young        # 또는 가진 <이름>@k2young마다
```

예전 플러그인은 이제 `k2young`을 설치해 주는 빈 껍데기입니다. 다음 세션을 시작할 때 `k2young`이 껍데기를 지우고 재시작하라고 알려 줍니다. 자동 업데이트를 켜 두었다면 저절로 진행됩니다.

**단독 설치본 `<이름>@<이름>`을 쓰던 경우:** 위처럼 `k2young`을 설치하세요. 다음 세션을 시작할 때 예전 설치본을 지우고, 예전 마켓플레이스도 GitHub(`K2YOUNG/<이름>-plugin`)에서 추가한 것이면 지운 뒤 재시작하라고 알려 줍니다. 폴더나 URL로 추가한 마켓플레이스는 알림에 이름이 나오니 직접 지우세요.

설정은 없어지지 않습니다. 꺼 두었던 스킬은 `k2young` 안에서 다시 켜지며, 알림에 어떤 스킬인지 나옵니다. 정리는 세션 시작과 재개(resume) 때 사용자 범위 설치와 현재 프로젝트를 대상으로 돌아갑니다. 다른 프로젝트에 설치된 사본은 그 프로젝트에서 Claude Code를 시작할 때 정리됩니다.

### 업데이트

Claude Code는 외부 마켓플레이스를 기본적으로 자동 업데이트하지 않습니다.

- **자동 업데이트 켜기 (권장):** Claude Code에서 `/plugin` → **Marketplaces** → **k2young** → 자동 업데이트 켜기.
- **직접 업데이트:**

  ```
  claude plugin marketplace update k2young
  claude plugin update k2young@k2young
  ```

  끝나면 `/reload-plugins`를 실행하거나 Claude Code를 다시 시작하세요.

## License

MIT.
