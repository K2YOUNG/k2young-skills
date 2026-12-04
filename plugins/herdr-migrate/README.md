# herdr-migrate

Move your coding agents out of separate apps and terminals into **one Herdr desktop-app
window**: one space, one tab per agent (Claude Code, Codex, Antigravity `agy`, optionally
Copilot CLI), each tab resuming the conversation you already had. Then let
`/hybrid-agent-orchestrator` route work between those tabs over `hc`.

Windows first; also macOS and Linux. Local agents only (no ssh).

```
Before                                   After
  Windows Terminal: claude                 Herdr app ─ space "Agents"
  VS Code: Codex extension                    ├─ Claude  (orchestrator; you talk here)
  Antigravity window: agy                     ├─ Codex   (same conversation, resumed)
  (copy-paste between them)                   └─ Agy     (same conversation, resumed)
                                           Claude ── hcroute.py ──▶ Codex / Agy
```

## Install

```sh
# from GitHub, once published
claude plugin marketplace add K2YOUNG/herdr-migrate-plugin
# or from a local copy of this folder
claude plugin marketplace add C:\path\to\herdr-migrate-plugin

claude plugin install herdr-migrate@herdr-migrate
```

You also need the **Herdr app** (it brings `hc`): on Windows run
`powershell -c "irm https://releases.herdr.dev/app/install.ps1 | iex"`, then open it once.
Python 3.8+ and Git for Windows are expected (Claude Code on Windows uses Git Bash).

**All my plugins in one install:** `claude plugin marketplace add K2YOUNG/k2young-skills` and then `claude plugin install all@k2young`. One update keeps them all current ([K2YOUNG/k2young-skills](https://github.com/K2YOUNG/k2young-skills)).

제 플러그인 전체를 한 번에 설치하려면 [K2YOUNG/k2young-skills](https://github.com/K2YOUNG/k2young-skills)를 보세요.

## Use

In Claude Code, say: *"Move my agents into Herdr"* (or run `/herdr-migrate:herdr-migrate`).
Claude walks through:

1. `doctor` — Herdr app, hc and agent CLIs installed? window reachable? what is running?
2. `discover` — recent Claude / Codex / agy / Copilot sessions you can carry over.
3. `plan` — you pick the project folder and, per agent, a session to resume, `new` or `skip`.
4. `apply` — dry run first; with your yes it creates the space and tabs.
5. `verify` — every tab live and reporting status; first-run trust screens are yours to answer.
6. `snippet` — a note in `~/.claude/CLAUDE.md` so the orchestrator uses `hcroute.py`.

Undo with `rollback` (closes the space; transcripts stay).

## Safety

- `apply` refuses to resume a session that is still open in another app (two writers fork a
  transcript), and recognises when you try to carry over the very Claude session you are using:
  it then gives you a one-line handoff to run after `/exit`, and the conversation continues in
  the new Claude tab.
- Nothing answers an agent's prompts for you. `hcroute.py` never types into an agent that is
  blocked or still on a startup screen; `--queue` only queues behind a working turn.
- Every change is dry-run first; CLAUDE.md is backed up before it is edited; transcripts are
  never touched.

## Limits

- The chat-style layout some people use (Herdr Chat Plus) does not run on native Windows yet; you
  get the standard layout with one tab per agent. Details: `skills/herdr-migrate/references/windows.md`.
- Live-tested on macOS (Herdr app 0.1.17, hc 0.1.22). Native Windows is covered by unit tests of
  the Windows-specific parsing, not yet by a live run.

## Files

```
skills/herdr-migrate/SKILL.md          the procedure Claude follows
skills/herdr-migrate/scripts/migrate.py  doctor | discover | plan | apply | verify | rollback | snippet
skills/herdr-migrate/scripts/hcroute.py  ls | read | send | wait | ask   (the orchestrator's hc transport)
skills/herdr-migrate/references/windows.md
tests/test_migrate.py                   python -m unittest discover -s tests
```

MIT license.
