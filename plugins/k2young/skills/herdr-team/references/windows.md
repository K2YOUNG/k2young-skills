# Windows notes

## What is verified and what is not

| Part | Status |
|---|---|
| `team_setup.py doctor / apply / status / uninstall`, `teamctl up / status / send / result`, resume after a kill, hmsg relay round trip (agy → head, head → agy job → result file → DONE) | Run end to end on macOS against Herdr app 0.1.x, one machine |
| Unit tests (routing, names, notes, launchers, Windows-shaped paths) | `python3 -m unittest discover -s tests/herdr-team` |
| The same on native Windows | **Not run yet.** The code paths that differ are listed below; report what breaks |

## Install on Windows

- Herdr app (installs `herdr-app` and `hc`), in PowerShell:
  `powershell -c "irm https://releases.herdr.dev/app/install.ps1 | iex"`
- Python 3.8+ from python.org (`python` or `py -3`). `python3` may be the Microsoft Store stub.
- Git for Windows: Claude Code's Bash tool runs in Git Bash.
- Claude Code; agy, Copilot CLI and Codex if the person wants those workers.

## Windows-only code paths

- **No shell in between.** Every process is started from an argv list. Workers started by `teamctl up`
  run their CLI directly; npm shims (`copilot.cmd`, `codex.cmd`) are run through `cmd.exe /d /c`, and
  `.ps1` shims through `powershell -File`. Each worker gets a one-line first prompt ("Read <file> and follow
  it") because `cmd.exe` cuts arguments at a line break.
- **The `hmsg` command.** Agents call hmsg from PowerShell (agy, Copilot, Codex) or Git Bash (Claude).
  `apply` writes `hmsg.cmd` (PowerShell, cmd) and an extensionless `hmsg` (Git Bash) next to `hmsg.py`. If
  `%USERPROFILE%\.local\bin` is on PATH (Claude Code's native installer puts it there), copies go there and
  agents type `hmsg`. Otherwise agents use the full path with forward slashes
  (`C:/Users/<you>/.hmsg/bin/hmsg.cmd`), which PowerShell, cmd and Git Bash all accept. A home folder with
  a space and no `.local\bin` on PATH stops `apply` with instructions.
- **PATH seen by agents** is the Herdr core's. After changing PATH, restart the Herdr app before `apply`.
- **Text is UTF-8 everywhere** (files, child processes, console output), so a cp949 console and Korean
  folder names do not break anything.
- **Atomic writes** retry briefly when Windows refuses to replace a file another process has open.
- **Conversation ids.** Claude workers are started with `--session-id <uuid>`, so the id is known up
  front. agy's id is the new file in `%USERPROFILE%\.gemini\antigravity-cli\conversations` right after it
  starts.
- **Tab names.** `teamctl up` names each worker's tab with `herdr-app do tab.rename` when the Herdr app
  runs on the head's machine.

## First start

- Claude asks to trust each new folder, agy asks once per folder, Codex may show a hooks review or an
  update offer. These wait in the tab until the person answers them; the head reports which tab.
- Codex must run as `codex --no-daemon` under Herdr; `teamctl` always adds it.

## Chat view

The chat-style layout (Chat Plus) does not run on native Windows (it calls `sh`, `pgrep`, `lsof`). The
default Herdr layout works: one tab per agent with live status.
