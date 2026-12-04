# Windows notes

## What is verified and what is not

| Part | Status |
|---|---|
| Discovery, planning, process parsing, snippet, name resolution | Unit-tested, including Windows-shaped inputs (PowerShell `Win32_Process` JSON, npm `.cmd` chains, quoted paths) |
| `apply`, `verify`, `verify --ping`, `rollback`, `hcroute.py send/ask/wait/read` | Run end to end against a live Herdr app 0.1.17 / hc 0.1.22 **on macOS** |
| The same on native Windows | **Not run yet.** The code paths that differ are listed below; report what breaks |

Windows-only code paths: `pid_alive` (ctypes `OpenProcess` + `GetExitCodeProcess`), process
listing through `Get-CimInstance Win32_Process`, tool lookup fallbacks in `%LOCALAPPDATA%`, and
`CREATE_NO_WINDOW` on every child process. Herdr itself wraps each tab's command in the person's
interactive shell (PowerShell 7 when present), which is also what makes npm `.cmd` shims such as
`codex.cmd` start.

## Install

- Herdr app (installs `herdr-app` and `hc`): PowerShell
  `powershell -c "irm https://releases.herdr.dev/app/install.ps1 | iex"`.
  The terminal `herdr` (`https://herdr.dev/install.ps1`) is a different program; it is fine to
  keep it, but agents in the app are reached with `hc`, not `herdr`.
- Python 3.8+: `python` or `py -3`. `python3` may be the Store stub.
- Git for Windows: Claude Code's Bash tool runs in Git Bash, and the orchestrator's
  `agy-delegate.sh` is a bash script.
- hc settings on Windows live in `%APPDATA%\herdr-core\config.toml` (not `~/.config/herdr-core`).
  `draft_wait` there controls how long sends wait for a half-typed message.

## Paths and quoting

- Every child process is started without a shell, argv as a list, so paths with spaces and
  Korean folder names need no extra quoting inside the scripts.
- `hcroute.py --file` exists so the orchestrator never has to put a multi-line contract on a
  PowerShell or Git Bash command line. Contracts over ~3500 characters are sent as
  "read the contract in <path>".
- The CLAUDE.md note uses the absolute forward-slash path to `hcroute.py`
  (`C:/Users/<you>/.config/herdr-migrate/bin/hcroute.py`), which both Git Bash and PowerShell
  accept. `~` is not expanded for external programs in PowerShell.
- Console output is forced to UTF-8 so a cp949 console does not crash on Korean text.

## Agents on Windows

- Codex must run as `codex --no-daemon` under hc; the plan always adds it. Without it a shared
  Codex daemon runs commands outside the terminal and under the first terminal's identity.
- First start in a new folder: Claude asks to trust the folder, Codex may ask to review hooks or
  offer an update, agy may ask to trust the folder. These show as `STARTUP SCREEN` in verify. The
  person answers them in the tab.
- Antigravity IDE (the editor) keeps its conversations apart from the agy CLI
  (`~/.gemini/antigravity` vs `~/.gemini/antigravity-cli`). They cannot be resumed in the CLI.
- Claude Code's Windows desktop app (the Electron "Claude" app) is not Claude Code CLI; doctor
  ignores it.

## Chat view

The colleague's chat layout is AIPIXZ/herdr-chat-plus (a fork of naruse/herdr-chat), plus local
patches. It does not run on native Windows today:

- Its transcript finder (`mods/chat/source.js`) runs `sh -c` scripts with `pgrep`, `lsof`,
  `ps -o args` and `/proc/<pid>/fd` to find which transcript an agent writes. None exist for
  native Windows processes; Git Bash's `ps` only sees MSYS processes.
- Other mods call `exec("sh", ["-c", "sleep 1.5"])`, `cp`, `cat` and `python3` directly.
- Upstream says development checks use Herdr App 0.1.15 on macOS and the snapshot is not a
  validated cross-platform release.

Porting means replacing those calls with Windows-native ones (process tree and command lines from
`Win32_Process`; Claude via `%USERPROFILE%\.claude\sessions\<pid>.json`; Codex via the newest
rollout for the folder; agy via `--conversation=` on the command line; `python` instead of
`python3`; timers instead of `sleep`). That is a separate project and needs someone on Windows to
test it. Until then the default Herdr layout gives one window with a tab per agent and live
status; only the chat-style transcript view is missing.

On macOS and Linux Chat Plus works, with behaviours to disclose before installing: it starts
`claude -p --resume <id> --fork-session` for side chats and the command list (uses the account),
model switching copies and restores `~/.claude/settings.json` (a ~2 s window where concurrent
edits are lost), and the `spaces-chat` mod patches the app's `frame/settings/main.js` while the
layout shows. Install by copying files as its README describes; do not run its `install.py`
without reading it (it also edits `keys.json` and switches the layout).
