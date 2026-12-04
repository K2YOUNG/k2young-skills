# herdr-migrate

Move your coding agents out of separate apps and terminals into **one Herdr desktop-app
window**: one space, one tab per agent (Claude Code, Codex, Antigravity `agy`, optionally
Copilot CLI), each tab resuming the conversation you already had. Then let
`/k2young:hybrid-agent-orchestrator` route work between those tabs over `hc`.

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
# from GitHub
claude plugin marketplace add K2YOUNG/k2young-skills
# or from a local copy of this repo
claude plugin marketplace add C:\path\to\k2young-skills

claude plugin install k2young@k2young
```

You also need the **Herdr app** (it brings `hc`): on Windows run
`powershell -c "irm https://releases.herdr.dev/app/install.ps1 | iex"`, then open it once.
Python 3.8+ and Git for Windows are expected (Claude Code on Windows uses Git Bash).

**All my skills in one install:** herdr-migrate is one of the skills in the `k2young` plugin, so `claude plugin install k2young@k2young` gives you all of them. One update keeps them all current ([K2YOUNG/k2young-skills](../../README.md)).

herdr-migrate는 `k2young` 플러그인에 든 스킬 중 하나라서, `k2young@k2young`을 설치하면 제 스킬 전체가 함께 설치됩니다. 자세한 내용은 [K2YOUNG/k2young-skills](../../README.md)를 보세요.

## Use

In Claude Code, say: *"Move my agents into Herdr"* (or run `/k2young:herdr-migrate`).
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
  get the standard layout with one tab per agent. Details: [`references/windows.md`](../../plugins/k2young/skills/herdr-migrate/references/windows.md).
- Live-tested on macOS (Herdr app 0.1.17, hc 0.1.22). Native Windows is covered by unit tests of
  the Windows-specific parsing, not yet by a live run.

## Files

```
plugins/k2young/skills/herdr-migrate/SKILL.md          the procedure Claude follows
plugins/k2young/skills/herdr-migrate/scripts/migrate.py  doctor | discover | plan | apply | verify | rollback | snippet
plugins/k2young/skills/herdr-migrate/scripts/hcroute.py  ls | read | send | wait | ask   (the orchestrator's hc transport)
plugins/k2young/skills/herdr-migrate/references/windows.md
tests/herdr-migrate/test_migrate.py                     python3 -m pytest tests/herdr-migrate   (from the repo root)
```

MIT license.
