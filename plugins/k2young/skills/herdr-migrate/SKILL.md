---
name: herdr-migrate
description: Move a person's coding agents (Claude Code, Codex, Antigravity agy, optionally Copilot CLI) out of separate apps and terminals into ONE Herdr desktop-app window — one space, one tab per agent, each resuming its existing conversation — and point hybrid-agent-orchestrator's herdr rung at hc through hcroute.py. Windows first, also macOS and Linux; local agents only. Use when the user says "move my agents into herdr", "set up herdr like my colleague", "one herdr window for claude, codex and agy", "migrate to the herdr app", "herdr 하나로 옮겨줘", "에이전트를 herdr 앱으로 합쳐줘", or asks to make /hybrid-agent-orchestrator talk to agents that live in the Herdr app.
license: MIT
---

# herdr-migrate

Target: the person stops juggling a Claude Code terminal, a Codex window and an Antigravity
window. Everything runs as tabs of one Herdr app space; the Claude tab is the orchestrator and
reaches the others through `hc`.

```
Herdr app ─ space "Agents" (project folder)
   ├─ tab Claude   claude --resume <id>              ← orchestrator, the person talks here
   ├─ tab Codex    codex --no-daemon resume <id>
   └─ tab Agy      agy --conversation=<id>
Claude ──hcroute.py ask codex/agy──▶ hc send / wait / read   (no ssh, no terminal herdr)
```

Scripts are in `${CLAUDE_SKILL_DIR}/scripts/`: `migrate.py` (doctor, discover, plan, apply,
verify, rollback, snippet) and `hcroute.py` (the transport). State goes to
`~/.config/herdr-migrate/` (on Windows `C:\Users\<you>\.config\herdr-migrate\`).

## Rules

- Dry run first. `apply` and `rollback` change nothing without `--yes`; show the dry run to the
  person and get a yes before adding it.
- Never answer an agent's prompt for the person (trust folder, hooks review, login, update,
  permissions). Tell them which tab needs them. `hcroute.py send` refuses blocked or silent agents
  for the same reason.
- Never resume a session that is still open in another app: two processes writing one transcript
  fork it, and the next resume silently loses one branch. `apply` checks this.
- Ask before writing the person's `CLAUDE.md` (`snippet --write`). It makes a backup.
- Transcripts are never edited or deleted; rollback only closes the Herdr space.
- `verify --ping` sends each agent one short message (a few tokens). Ask first.

## Step 0: pick the Python command

Run `python3 --version`, then `python --version`, then `py -3 --version`; use the first that
prints 3.8 or newer as `PY` below. On Windows `python3` is often the Microsoft Store stub, so
`python` or `py -3` is usual. Run the commands from Claude Code's Bash tool (Git Bash on Windows)
and quote the script path.

## Step 1: doctor (read-only)

```sh
PY "${CLAUDE_SKILL_DIR}/scripts/migrate.py" doctor
```

It reports herdr-app / hc, whether the Herdr window answers, each agent CLI with its version,
agent processes running now, and `READY: yes|no`.

- `herdr-app` or `hc` missing: the person installs the Herdr app (it installs hc too). Windows
  PowerShell: `powershell -c "irm https://releases.herdr.dev/app/install.ps1 | iex"`;
  macOS/Linux: `curl -fsSL https://releases.herdr.dev/app/install.sh | sh`. Having only the
  terminal `herdr` is not enough: this migration targets the app. Never run an installer yourself;
  give the command and let the person run it.
- Window not reachable: the person opens the Herdr app, then run doctor again.
- An agent CLI missing: plan will skip it; say so. If doctor notes "Antigravity IDE state but no
  agy CLI", IDE conversations cannot move into the CLI; offer a fresh agy tab.

## Step 2: discover, then ask

```sh
PY "${CLAUDE_SKILL_DIR}/scripts/migrate.py" discover --days 14 [--project <folder>]
```

Lists recent sessions per agent: id, last update, LIVE (a process holds it), folder, first prompt.
Codex sessions from the VS Code extension or the desktop app live in the same store and can be
resumed by the CLI; Claude Code sessions from the VS Code extension too.

Ask the person (AskUserQuestion), in their language:
1. The project folder the agents should work in.
2. Per agent: carry over which session (`last` = newest in that folder, or an id from the list),
   start `new`, or `skip`. Copilot is skipped unless they want it.
3. The space name (default `Agents`).

## Step 3: plan

```sh
PY "${CLAUDE_SKILL_DIR}/scripts/migrate.py" plan --project "<folder>" \
   --claude last|new|skip|<id> --codex ... --agy ... [--copilot ...] [--space Agents]
```

Writes `fleet.json` and prints the tabs and exact commands. The first agent in `--order`
(default claude) is the orchestrator. A resumed session whose recorded folder differs from the
project starts in its own folder (Claude only finds a session from its folder); the plan says so.

## Step 4: apply

```sh
PY "${CLAUDE_SKILL_DIR}/scripts/migrate.py" apply            # dry run: commands + checks
PY "${CLAUDE_SKILL_DIR}/scripts/migrate.py" apply --yes      # after the person agrees
```

`BLOCKED` reasons and what to do:
- *session … is open in pid …*: the person closes that window or app (or `/exit`s it), then
  re-run. `--force` only if they are sure the process is stale.
- *session … is THIS conversation*: the person chose to carry over the Claude session you are
  running in. That works, as a handoff: tell them to (1) exit this Claude Code (`/exit`), (2) run
  the printed `apply --yes --plan …` line in PowerShell or a terminal. The new Claude tab resumes
  this same conversation inside Herdr; there, they say "verify the migration" and you continue
  from Step 5. Say this before they exit, because you will not see the output.
- *not on PATH* / *window not reachable*: fix as in Step 1.

On success it prints the space and terminal per tab, writes `state.json`, labels each terminal
`fleet.name=<agent>`, and copies `hcroute.py` to `~/.config/herdr-migrate/bin/`.

## Step 5: verify

```sh
PY "${CLAUDE_SKILL_DIR}/scripts/migrate.py" verify [--ping]
```

Per tab: `OK` (idle/working/done), `STARTUP SCREEN` (running, stopped at a trust, hooks-review,
login or update screen), `BLOCKED` (a permission prompt), `NOT RUNNING`, `EXITED`, `GONE`. For
anything but OK it prints the last screen lines. First starts usually stop at a trust or hooks
screen: the person answers it in that tab, then verify again. `--ping` (after asking) checks the
full send-wait-read loop on every OK agent and expects "PONG 42" back.

## Step 6: wire the orchestrator

`/hybrid-agent-orchestrator`'s herdr rung calls `herdr_sync.py`, which drives the terminal
`herdr`, not the app; it would find none of these agents. Give the orchestrator a standing note:

```sh
PY "${CLAUDE_SKILL_DIR}/scripts/migrate.py" snippet            # show it
PY "${CLAUDE_SKILL_DIR}/scripts/migrate.py" snippet --write    # after the person agrees
```

`--write` inserts (or replaces) a marked block in `~/.claude/CLAUDE.md` with a backup. The block
tells the orchestrator to use `hcroute.py` for the herdr rung on this machine; the one-shot rungs
(codex_bridge.py, agy-delegate.sh, `claude -p`) are unchanged. The person must start a new Claude
turn or tab for CLAUDE.md changes to load.

## Step 7: the chat view (be honest)

The person's colleague uses a chat layout (Herdr Chat Plus / herdr-chat). On native Windows it
does not work today: its transcript finder runs `sh`, `pgrep`, `lsof`, `ps` and `python3` through
the app, and upstream tests only on macOS. Say so, keep the default layout (agent tabs with live
status), and do not install it on Windows. On macOS or Linux it is an optional third-party add-on;
read `references/windows.md` § Chat view before offering it.

## Daily use (tell the person)

- One window: the space's tabs show each agent's status; a blocked tab is waiting for them.
- In the Claude tab, ask for work normally; with `/hybrid-agent-orchestrator` it routes prose,
  figures and bulk work to the Codex and Agy tabs and the person can watch them work.
- Transport commands the orchestrator uses (write the contract to a file first):

```sh
PY ~/.config/herdr-migrate/bin/hcroute.py ls
PY ~/.config/herdr-migrate/bin/hcroute.py ask codex --file contract.md --timeout 900
PY ~/.config/herdr-migrate/bin/hcroute.py send agy --file contract.md
PY ~/.config/herdr-migrate/bin/hcroute.py wait agy --timeout 900
PY ~/.config/herdr-migrate/bin/hcroute.py read agy --lines 120
```

Exit codes: 0 ok, 3 not found or ambiguous, 4 still working at timeout, 5 busy or silent,
6 a message arrived for you, 9 blocked (needs the human), 11 the program ended.

## Undo

```sh
PY "${CLAUDE_SKILL_DIR}/scripts/migrate.py" rollback          # dry run
PY "${CLAUDE_SKILL_DIR}/scripts/migrate.py" rollback --yes    # close the space
```

It refuses while an agent is working (unless `--force`), prints how to continue each
conversation in the old apps, and leaves every transcript in place. Remove the CLAUDE.md block
by deleting the text between `<!-- herdr-migrate:begin -->` and `<!-- herdr-migrate:end -->`.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Codex tab stops at "Hooks need review" | Codex's own hooks check. The person picks an option in the tab. |
| Claude says "No conversation found" | It was resumed from another folder. Re-plan; the plan uses the session's own folder when it is known. |
| A tab shows a shell prompt | The agent exited (logged out, crashed, update finished). Read the screen; start it again in that tab. |
| `hcroute.py codex` is ambiguous | Two Codex terminals. Use the address from `hcroute.py ls` or the tab title. |
| Codex commands run outside the tab | It was started without `--no-daemon`. The plan always adds it. |
| Status never appears on Windows for an npm-installed agent | Herdr detects agents through npm/node wrappers, but if status stays silent, install the agent's native build or report it. |

Windows specifics, untested paths and the chat view: `references/windows.md`.
