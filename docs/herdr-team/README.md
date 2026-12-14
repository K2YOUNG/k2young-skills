# herdr-team

A permanent team of coding agents in the **Herdr desktop app**. You talk to one Claude Code session, the
**head**. The head starts its workers (Claude, Antigravity `agy`, Copilot, Codex) as its children in Herdr,
gives each a job, checks the results and answers you. Every pair of agents can message each other: two
Claudes with Claude Code's own SendMessage, every other pair with **hmsg**, a small relay that comes with the
skill.

Windows, macOS and Linux. One machine, or several machines your Herdr app reaches.

```
Herdr app ─ space "Team"
  ├─ head          (Claude; you talk here)
  ├─ claude-pc-1   (worker, child of head)
  ├─ claude-pc-2   (worker)
  └─ agy-pc-1      (worker)
  hidden: hmsg-relay

head ── SendMessage ──▶ claude-pc-1 / claude-pc-2
head ── hmsg ─────────▶ agy-pc-1  ──▶ "[hmsg] New message …" typed into the tab when it is idle
```

## Install

```sh
claude plugin marketplace add K2YOUNG/k2young-skills
claude plugin install k2young@k2young
```

You also need the **Herdr app** (it brings `hc`). On Windows:
`powershell -c "irm https://releases.herdr.dev/app/install.ps1 | iex"`, then open it once. Python 3.8+,
and on Windows Git for Windows (Claude Code's Bash tool runs in Git Bash).

## Use

In Claude Code, on the machine where the Herdr app runs, say *"Set up a team of agents in Herdr"* (or
`/k2young:herdr-team`). Claude checks what is installed, asks you a few questions (which workers, their
names, where they work), writes `~/team.json`, shows a dry run and then sets it up. Afterwards, open the
**Team** space and talk to the head.

The first time, Claude Code asks each agent to trust its folder (agy asks once per folder). Answer those in
the tabs; the head tells you which ones are waiting.

## How a job runs

1. You ask the head for something bigger than a quick answer.
2. The head opens a job (`j3`), picks a shape (split it between workers, a pipeline, two workers in
   parallel then merge, a debate, make-and-review, or open exploration) and tells you who does what.
3. Each worker gets the job text, writes its full result to `<its folder>/.team/results/j3/t1.md` and replies
   in one line: `DONE j3/t1: …` or `QUESTION j3/t1: …`.
4. The head reads the results, checks them, and answers you.

If the queued tasks need more independent workers than the team has, and neither waiting nor subagents
(a Claude worker's Agent tool or workflow, agy's /swarm) can handle them, the head may start **temporary
workers** (`tmp-agy-pc-1` and so on). It tells you when it does. When the overload is over it removes them and
deletes their conversations; their result files stay. `"temp": {"max": 3}` in team.json caps how many run at
once (default 3); `"max": 0` turns this off.

## Commands (for reference; Claude runs them)

| Command | What it does |
|---|---|
| `team_setup.py doctor` | What is installed here, and which machines Herdr reaches |
| `team_setup.py apply team.json [--dry-run] [--no-notes]` | Install hmsg, the messaging notes, the relay, the head's folder and the Team space |
| `team_setup.py status team.json` | Is the relay up; the team's status |
| `team_setup.py start-head team.json` | Bring the head back (same conversation) |
| `team_setup.py uninstall team.json [--keep-hmsg]` | Remove hmsg, the notes and the relay; keep folders, spaces and conversations |
| `./teamctl up` / `status` / `send` / `result` / `wait` / `read` | The head's own helper, in its folder |
| `./teamctl temp add` / `ls` / `rm` / `gc` | The head's temporary workers: start one for a job, list, remove (deletes its conversation) |
| `hmsg send <name> "…"` / `ls` / `read <id>` / `inbox` / `status` | Messages, for any agent |

## What changes on your machine

- `~/.hmsg/` (hmsg, its launchers and its mailbox), plus `hmsg` / `hmsg.cmd` in `~/.local/bin` on Windows
  when that folder is on PATH.
- A marked note in `~/.claude/CLAUDE.md`, `~/.gemini/GEMINI.md`, `~/.copilot/copilot-instructions.md` and
  `~/.codex/AGENTS.md`, for the tools you have, with a dated backup of each file.
- The head's folder (default `~/team-head`) and a `.team/` folder in each worker's folder.
- A Team space in the Herdr app and a hidden `hmsg-relay` terminal.

`uninstall` takes back the first two and stops the relay.

## Good to know

- Messages between agents are requests, not orders. Every note says so, and hmsg frames every message that
  way, but any agent on the team can still ask another to do something: keep secrets out of shared folders.
- Claude and agy workers resume their own conversation when they restart; Copilot and Codex start a new one.
- Codex runs as `codex --no-daemon` under Herdr.
- Remote Control (open the head from the Claude app or phone) is optional: `"remote_control": true`.
- The chat-style layout Chat Plus does not run on native Windows; the default Herdr layout does.
- Tested end to end on macOS. Native Windows has unit tests for its code paths but has not been run by the
  author yet: please report what breaks ([references/windows.md](../../plugins/k2young/skills/herdr-team/references/windows.md)).

한국어 안내: [GUIDE.ko.md](GUIDE.ko.md)
