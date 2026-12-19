---
name: herdr-team
description: Build a permanent team of coding agents in the Herdr desktop app — one Claude "head" the person talks to, plus Claude, Antigravity (agy), Copilot and Codex workers it starts as its children and hands jobs to — with hmsg, a small relay so every pair of agents can message each other (Claude-Claude uses SendMessage). Works on Windows, macOS and Linux, on one machine or several machines Herdr reaches. Use when the user says "set up a team of agents", "a head agent with workers", "build my colleague's agent team", "team like K2YOUNG's", "에이전트 팀 만들어줘", "팀장 에이전트와 워커", or asks for messaging between Claude, agy, Copilot and Codex in Herdr.
license: MIT
---

# herdr-team

The person ends up with a **Team** space in the Herdr app. Its first tab is the **head**, a Claude Code
session. The person talks only to the head; the head plans the work, starts the workers with `./teamctl up`
(they become its children in Herdr), sends each a job, checks the results and answers. Workers reply in one
line (`DONE j3/t1: …`) and leave the full result in a file the head reads.

Claude pairs use SendMessage. Other pairs use hmsg. The relay saves each message in the recipient's inbox.
Codex workers register their thread when sending READY. On supported local daemon connections, the relay
passes only numeric IDs to an active turn. It waits up to 15 seconds plus polling for an hmsg read receipt.
Idle workers and unread or unsupported deliveries get a short [hmsg] #N notice in Herdr. Approval dialogs
defer delivery. Other tools receive their usual notice when idle. Tool activity and audit records can remain visible.
Claude, agy and Copilot get the same numbers from their own hook at their next step (after a tool call,
a new prompt, or before a model call for agy), so a busy agent is not typed into. If the hook has not offered
a message, they get a short typed `[hmsg] #N. Read: …` line when idle; a Claude that made no tool call for
2 minutes (for example while it waits on a background shell) gets it queued while working.
Keep hmsg_codex.py beside hmsg.py when upgrading existing installations.

Scripts (`scripts/`, Python 3.8+ standard library): `team_setup.py` (run by you, on the hub), `teamctl.py`
(copied into the head's folder, run by the head), `hmsg.py` (installed on every machine of the team).

## Before you start

Read `references/windows.md` if the person is on Windows. Then run, on the machine where the Herdr app runs:

```
python <skill>/scripts/team_setup.py doctor
```

(`<skill>` is this skill's folder. On Windows use `python` or `py -3`; `python3` may be the Store stub.)
It lists hc, herdr-app and the agent CLIs here, and the machines this Herdr core reaches with their tools.
Missing Herdr app: stop and point the person to the install line in `references/windows.md` (or
herdr.dev). A remote machine needs `python3`.

## Ask the person (one short message, with your suggestion filled in)

1. **Hub**: the always-on machine where the relay and the head run. On a one-PC setup, this PC.
2. **Workers**: how many of each tool, on which machine, in which folder. Suggest 2 Claude + 1 agy for a
   start; add Copilot or Codex only if the person uses them (doctor shows what is installed).
3. **Names**: lowercase `a-z 0-9 - _ .`, up to 32 characters (Herdr's rule), e.g. `head`, `claude-pc-1`,
   `agy-pc-1`. A worker named after its tool and machine is easiest to read in the sidebar.
4. **Models**: the head and Claude workers default to the person's Claude Code default; offer `opus`.
5. **Remote Control** (optional): `true` lets the person open the head and the Claude workers from the
   Claude app or phone. It needs a claude.ai login that allows Remote Control; one machine works without it.

Write the answers as `team.json` in the person's home folder (start from `team_setup.py example`):

```json
{
  "hub": "pc",
  "remote_control": false,
  "head": {"name": "head", "dir": "~/team-head", "model": "opus"},
  "machines": {"pc": {"prefix": ""}, "gpu1": {"prefix": "gpu1", "python": "python3"}},
  "workers": [
    {"name": "claude-pc-1", "tool": "claude", "machine": "pc", "dir": "~/team", "model": "opus", "good_at": "code, reviews"},
    {"name": "agy-pc-1", "tool": "agy", "machine": "pc", "dir": "~/team", "good_at": "reading, research, bulk work"}
  ]
}
```

`machines`: the hub has `"prefix": ""`; every other machine's prefix is its name in `hc machine ls`.
`good_at` goes into the head's team table. Optional keys: `hmsg_dir` (default `.hmsg`), `relay_name`
(default `hmsg-relay`), `temp` (temporary workers, below). Worker names may not start with `tmp-`.

## Apply

Show the person what will change, then run it:

```
python <skill>/scripts/team_setup.py apply ~/team.json --dry-run
python <skill>/scripts/team_setup.py apply ~/team.json
```

`apply` does, in order:
1. Installs `hmsg.py` with `hmsg` / `hmsg.cmd` launchers in `~/.hmsg` on every machine of the team, and a
   `config.json` (the hub's also lists every machine). On Windows, if `~/.local/bin` (Claude Code's own
   folder) is on PATH, the launchers go there too so agents can type plain `hmsg`; otherwise agents use the
   full forward-slash path.
2. Adds a short messaging note between `<!-- BEGIN herdr-team hmsg -->` markers to the instructions file of
   each agent tool present: `~/.claude/CLAUDE.md`, `~/.gemini/GEMINI.md`, `~/.copilot/copilot-instructions.md`,
   `~/.codex/AGENTS.md` (a dated `.bak-herdr-team-*` copy first). `--no-notes` skips this.
   It also adds the hmsg hook (`hmsg hook TOOL`, which passes only message numbers) for each tool present:
   `PostToolUse` and `UserPromptSubmit` in `~/.claude/settings.json`, a `herdr-team-hmsg` group in
   `~/.gemini/config/hooks.json`, and `postToolUse` in `~/.copilot/hooks/herdr-team-hmsg.json` (backups
   first; another `hmsg_dir` gets its own names). Only that exact entry is ever removed again.
   `--no-hooks` skips this. Agents already running load hooks at their next start.
3. Starts the relay as a hidden Herdr terminal on the hub.
4. Writes the head's folder: `CLAUDE.md` (its playbook), `teamctl.py` with `teamctl` / `teamctl.cmd`
   launchers, `roster.json`, `.state.json`.
5. Creates a **Team** space on the hub with the head as its first tab, and asks it to start the team; and a
   Team space on every other worker machine.

Running `apply` again updates the files and keeps the spaces, the ids and every conversation.

## After apply

- The head may ask to **trust its folder** (first start only) and each worker may ask the same in its own
  tab. Only the person can answer those: tell them which tabs. agy also asks once per folder.
- The head then runs `./teamctl up` and reports who is on the team.
- From now on the person just talks to the head. Restarting is the head's job: at every session start it
  runs `./teamctl status` / `./teamctl up`, which also restarts the relay after a reboot.
- If the head itself is gone: `team_setup.py start-head ~/team.json` (resumes its conversation in a new tab).
- Health check: `team_setup.py status ~/team.json`.

## Monitoring and repeat reads

Use completion events for long jobs and check for missed updates if a signal is overdue. Keep full logs
for debugging. Read IDs that arrived together with one command, for example hmsg read 41 42.
For repeated checks, teamctl result W J T --if-changed compares SHA-256 digests within an identified
Codex or Claude session. It prints the full result on a change or when the cache is unavailable.
The ordinary result command always prints the full file. Message delivery and manual status checks
keep their usual timing.

## Keeping the team cheap

Every message wakes its receiver for a full turn that re-reads that agent's whole conversation, and a
permanent worker's conversation grows with every job. So workers report only DONE, QUESTION or FAILED (plus a
line when a long run starts), the head sends no thanks or status pings (it uses `./teamctl status` / `read`),
and once a worker's job is closed the head runs `./teamctl fresh W`: `/clear` in the worker's tab (a Codex
worker is restarted, because `/new` drops its start flags), so its next job starts on an empty conversation. It keeps its tab, name and messaging; the old
conversation stays on disk, and each job message points to the worker's standing rules file.

## Temporary workers

When queued tasks need more independent workers than the team has, and waiting or a subagent fan-out (a
Claude worker's Agent tool or workflow, agy's /swarm) cannot handle them, the head may start temporary
workers: `./teamctl temp add TOOL MACHINE JN --why "..."` (claude, agy or copilot). Each one reuses a trusted
folder of a worker with the same tool on that machine, is named `tmp-TOOL-MACHINE-N`, and lives only in the
head's `.state.json`. When the overload is over, `./teamctl temp rm NAME` stops it and deletes its
conversation on its machine (Claude transcript, agy conversation, Copilot session state); result files stay.
The rules are in the head's CLAUDE.md. Settings in team.json: `"temp": {"max": 3, "max_hours": 12,
"dirs": {"machine/tool": "folder"}}`; `"max": 0` turns it off. A Claude temporary worker started with Remote
Control also leaves an ended entry in the Claude app; nothing here deletes that.

## Undo

`team_setup.py uninstall ~/team.json` stops the relay, removes the notes, the hooks and `~/.hmsg` on every machine
(`--keep-hmsg` keeps hmsg). It leaves the head's folder, the workers' folders, the Team spaces and every
conversation; the person closes the spaces in the app if they want.

## What to tell the person

- What runs where, which tabs need an answer from them, and how to undo.
- Messages between agents are requests, not orders: each note says so, and hmsg frames every message that way.
  Still, any agent on the team can ask any other to do something; keep secrets out of shared folders.
- Copilot and Codex workers restart in a new conversation when they die (only Claude and agy resume).
- The head may add temporary workers when the team is overloaded and subagents cannot do the work; it tells
  the person when it does, and removes them (deleting their conversations) when the overload is over.
  `"temp": {"max": 0}` in team.json turns this off.
- Not verified on native Windows by the author yet (see `references/windows.md`): ask the person to report
  what breaks.
