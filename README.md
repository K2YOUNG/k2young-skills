# K2YOUNG's Claude Code plugins

One marketplace for all my Claude Code plugins. Install the `all` bundle once and you get
every plugin; when a plugin changes or a new one is added, one update brings it in.

[한국어 안내는 아래에 있습니다.](#한국어)

## Install everything

```
claude plugin marketplace add K2YOUNG/k2young-skills
claude plugin install all@k2young
```

Restart Claude Code. `all` is a bundle: it has no skills of its own and installs the plugins
below as dependencies.

Or let your coding agent do it. Paste this into Claude Code:

```
Install all plugins from the K2YOUNG/k2young-skills Claude Code marketplace for me (claude plugin marketplace add K2YOUNG/k2young-skills, then claude plugin install all@k2young), turn on auto-update for that marketplace if you can, and tell me when I need to restart.
```

## What's inside

| Plugin | What it does | Skill |
|---|---|---|
| [paper-similarity-graph](https://github.com/K2YOUNG/k2young-skills/tree/main/plugins/paper-similarity-graph) | Connected-Papers-style map of papers similar to one seed paper; Haiku reads the full papers. | `/paper-similarity-graph:paper-similarity-graph` |
| [hybrid-agents](https://github.com/K2YOUNG/k2young-skills/tree/main/plugins/hybrid-agents) | Routes work between Claude, Codex CLI, Antigravity (agy) and Herdr sessions by task type. | `/hybrid-agents:hybrid-agent-orchestrator` |
| [herdr-fleet](https://github.com/K2YOUNG/k2young-skills/tree/main/plugins/herdr-fleet) | Watch, message, approve, nudge and restart coding agents across machines in Herdr. | `/herdr-fleet:herdr-fleet` |
| [herdr-migrate](https://github.com/K2YOUNG/k2young-skills/tree/main/plugins/herdr-migrate) | Moves Claude Code, Codex and Antigravity into one Herdr app window. | `/herdr-migrate:herdr-migrate` |
| [ledger-to-notion](https://github.com/K2YOUNG/k2young-skills/tree/main/plugins/ledger-to-notion) | Payment screenshots, receipts and card/bank exports into a Notion household ledger. | `/ledger-to-notion:ledger-to-notion` |

Each plugin's folder under `plugins/` has its setup guide. You don't have to say the skill name: asking
in your own words ("make a connected papers graph for …") is enough.

Only want one? Install it by name, e.g. `claude plugin install herdr-fleet@k2young`.

## Moving from an old standalone install

Every plugin now lives in this repo under `plugins/`. The old single-plugin repos
(`K2YOUNG/<name>-plugin`) are archived and no longer updated.

**Just install from here, as above.** At the next session start, each plugin checks whether you
still have its old standalone copy (`<name>@<name>`). If so, it uninstalls that copy and removes the
old marketplace, then tells you to restart. Plugins you have not installed from `k2young` yet
are left alone. Nothing is lost: none of these plugins keep settings tied to the old install.

To do it by hand instead (or for a copy installed for another project), see the
[v1.0.1 release](https://github.com/K2YOUNG/k2young-skills/releases/tag/v1.0.1):
`claude plugin uninstall <name>@<name>` and `claude plugin marketplace remove <name>`.

## Stay up to date

Claude Code does not auto-update third-party marketplaces unless you turn it on.

- **Turn on auto-update (recommended):** in Claude Code run `/plugin`, open
  **Marketplaces**, choose **k2young**, and enable auto-update.
- **Or update by hand:**

  ```
  claude plugin marketplace update k2young
  claude plugin update all@k2young
  ```

  The second command updates the bundle and installs any plugin newly added to it. To pick
  up a new version of a single plugin, run `claude plugin update <plugin>@k2young`, or use
  **Update marketplace** in `/plugin` > Marketplaces, which updates everything installed
  from it. Run `/reload-plugins` or restart Claude Code afterwards.

## For maintainers

- Every plugin lives here under `plugins/<name>/`, and the marketplace points at those folders.
  The old `K2YOUNG/<name>-plugin` repos are archived and no longer updated.
- **Release a plugin:** change it under `plugins/<name>/` and bump `version` in its
  `.claude-plugin/plugin.json` in the same commit. Without a version bump, users do not receive the change.
- **Add a plugin:** put it in `plugins/<name>/`, add an entry with `"source": "./plugins/<name>"` to
  `.claude-plugin/marketplace.json`, add its name to `dependencies` in
  `plugins/all/.claude-plugin/plugin.json`, and bump the bundle's `version`. Users get it on their next
  `claude plugin update all@k2young`.
- Every plugin ships `hooks/migrate-standalone.sh` (cleans up old standalone installs). The source is
  `scripts/migrate-standalone.sh`: edit it there and copy it into every `plugins/<name>/hooks/` (a new plugin too).
- Check with `claude plugin validate .` before pushing.
---

## 한국어

제 Claude Code 플러그인을 한곳에 모은 마켓플레이스입니다. `all` 번들을 한 번 설치하면 모든 플러그인이 같이 설치되고, 플러그인이 바뀌거나 새로 추가되어도 업데이트 한 번이면 반영됩니다.

### 전체 설치

```
claude plugin marketplace add K2YOUNG/k2young-skills
claude plugin install all@k2young
```

설치 후 Claude Code를 다시 시작하세요. `all`은 자체 스킬이 없는 묶음 플러그인이고, 아래 플러그인들을 의존성으로 설치합니다.

### 들어 있는 플러그인

| 플러그인 | 하는 일 |
|---|---|
| [paper-similarity-graph](https://github.com/K2YOUNG/k2young-skills/tree/main/plugins/paper-similarity-graph) | 논문 한 편과 비슷한 논문들을 Connected Papers처럼 지도로 그립니다. Haiku가 본문을 읽습니다. |
| [hybrid-agents](https://github.com/K2YOUNG/k2young-skills/tree/main/plugins/hybrid-agents) | 작업 종류에 따라 Claude, Codex CLI, Antigravity(agy), Herdr 세션에 일을 나눠 줍니다. |
| [herdr-fleet](https://github.com/K2YOUNG/k2young-skills/tree/main/plugins/herdr-fleet) | 여러 서버의 코딩 에이전트를 Herdr에서 감시하고, 메시지를 보내고, 권한 요청을 처리하고, 재시작합니다. |
| [herdr-migrate](https://github.com/K2YOUNG/k2young-skills/tree/main/plugins/herdr-migrate) | Claude Code, Codex, Antigravity를 Herdr 앱 창 하나로 옮깁니다. |
| [ledger-to-notion](https://github.com/K2YOUNG/k2young-skills/tree/main/plugins/ledger-to-notion) | 결제 스크린샷, 영수증, 카드·은행 내역을 Notion 가계부에 넣습니다. |

자세한 설정은 `plugins/` 아래 각 플러그인 폴더의 안내(GUIDE.ko.md)를 보세요. 스킬 이름을 몰라도 "이 논문으로 connected papers 그래프 만들어 줘"처럼 평소 말투로 요청하면 됩니다.

하나만 필요하면 이름으로 설치합니다. 예: `claude plugin install herdr-fleet@k2young`

### 예전 단독 설치에서 옮기기

모든 플러그인이 이제 이 저장소의 `plugins/` 아래에 있습니다. 예전 개별 저장소(`K2YOUNG/<이름>-plugin`)는 보관(archive)되어 더 이상 업데이트되지 않습니다.

**위의 설치 방법대로 여기서 설치하기만 하면 됩니다.** 다음 세션을 시작할 때 각 플러그인이 예전 단독 설치본(`<이름>@<이름>`)이 남아 있는지 확인하고, 있으면 그것과 예전 마켓플레이스를 지운 뒤 재시작하라고 알려 줍니다. 아직 `k2young`에서 설치하지 않은 플러그인은 건드리지 않습니다. 설정은 없어지지 않습니다.

직접 하려면(또는 다른 프로젝트에 설치된 경우) [v1.0.1 릴리스](https://github.com/K2YOUNG/k2young-skills/releases/tag/v1.0.1)를 보세요: `claude plugin uninstall <이름>@<이름>`, `claude plugin marketplace remove <이름>`.

### 업데이트

Claude Code는 외부 마켓플레이스를 기본적으로 자동 업데이트하지 않습니다.

- **자동 업데이트 켜기 (권장):** Claude Code에서 `/plugin` → **Marketplaces** → **k2young** → 자동 업데이트 켜기.
- **직접 업데이트:**

  ```
  claude plugin marketplace update k2young
  claude plugin update all@k2young
  ```

  두 번째 명령은 번들을 업데이트하고, 번들에 새로 추가된 플러그인도 설치합니다. 개별 플러그인의 새 버전은 `claude plugin update <플러그인>@k2young`으로 받거나, `/plugin` → Marketplaces의 **Update marketplace**로 한꺼번에 받습니다. 끝나면 `/reload-plugins`를 실행하거나 Claude Code를 다시 시작하세요.

## License

MIT. Each plugin carries its own license in its repo.
