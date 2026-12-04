# herdr-fleet: step-by-step guide

This guide takes you from nothing to a watched fleet of agents. Each step says what to
run and what you should see. If you are a coding agent following this guide for someone,
run the commands yourself and stop whenever a step says **(you)**: those are for the
person.

## 1. Check what you need

On the machine you will control everything from (usually your laptop):

```sh
claude --version      # Claude Code
python3 --version     # 3.8 or newer
hc --version          # Herdr desktop app CLI (herdr-core)
herdr --version       # terminal herdr (optional if you use the app)
```

You need Claude Code, Python 3, and at least one of `hc` or `herdr`.

- No Herdr yet? Install it from https://herdr.dev. **(you)** Read the install command
  before running it. A coding agent should not run a network install script without
  asking you first.
- The desktop app with `hc` is the easier route for several machines. The terminal
  `herdr` route needs an ssh bridge (step 7b).

## 2. Install the plugin

```sh
claude plugin marketplace add K2YOUNG/k2young-skills
claude plugin install k2young@k2young
```

**(you)** Restart Claude Code so it loads the skill.

## 3. Let the skill look around

In Claude Code, type `/k2young:herdr-fleet` or just "check my agents". The first
thing the skill runs is a read-only check:

```sh
python3 <plugin>/skills/herdr-fleet/scripts/fleet.py doctor
```

It ends with one line that decides what happens next:

| You see | Meaning |
|---|---|
| `BACKEND: hc` | The Herdr app's engine is running. Go to step 4. |
| `BACKEND: herdr-bridge` | You use the terminal herdr with a `topology.json`. Go to step 4, then 7b. |
| `BACKEND: setup-needed` | Herdr is installed but nothing is running or configured. Start the app, or see 7b. |
| `BACKEND: none` | Install Herdr first (step 1). |

## 4. Write your permission policy

```sh
python3 <plugin>/skills/herdr-fleet/scripts/fleet.py policy
```

This copies a starting policy to `~/.config/herdr-mgr/permission-policy.md`.
**(you)** Open it and replace `<PROJECT_DIR>` with the folders your agents may write in.
The policy decides which permission prompts can be approved automatically (reading
files, edits inside your project, …) and which always come to you (`rm -rf`,
`git push`, `sudo`, anything outside your project).

## 5. See your agents

```sh
python3 <plugin>/skills/herdr-fleet/scripts/hc-act.py ls
```

Each line is one agent: its address (`t7`, or `server1/t3` on another machine), its
name, its status (`working`, `idle`, `blocked`, `done`) and its kind. Then try:

- "read what server1/t3 is doing" → `hc-act.py read <who>`
- "which agents are blocked?" → `hc-act.py pending`
- "tell reviewer to also check the tests" → `hc-act.py send <who> "<text>"`

## 6. Watch them (dry run first)

Ask Claude to "watch my agents". It starts the watcher under its Monitor tool and wakes
up only when something needs attention:

| Line | Meaning |
|---|---|
| `BLOCKED` / `STILL BLOCKED` | an agent is waiting at a permission prompt |
| `STALLED` | an agent has said "working" for a long time with no change |
| `ERROR`, `EXITED` | an agent hit an error or ended |
| `MACHINE`, `LINK` | a machine went up or down, or your network changed |

In **dryrun** mode (the default), Claude reads each blocked prompt, decides what the
policy says, writes "WOULD-APPROVE" or "WOULD-ESCALATE" to
`~/.config/herdr-mgr/decisions.log`, and tells you. Nothing is sent to any agent.

**(you)** After a while, read `decisions.log`. If you agree with the decisions, say
"go live". From then on, prompts the policy allows are approved automatically, and
everything else waits for you. Say "go back to dry run" at any time.

The Monitor tool stops after at most 30 minutes; ask Claude to start the watcher again.

## 7a. Add another machine (hc)

```sh
hc machine add <ssh-target> --name server1 --install
hc machine ls
```

`<ssh-target>` is whatever you type after `ssh` (a `~/.ssh/config` alias is best). Agents
on it then show up as `server1/t…`. For shared accounts or cluster nodes, see
`<plugin>/skills/herdr-fleet/references/hc-backend.md`.

## 7b. Terminal herdr with ssh (herdr bridge)

Follow `<plugin>/skills/herdr-fleet/references/herdr-bridge.md`. In short: label each agent
pane, run `herdr_sync.py init`, list the agents in `~/.config/herdr-mgr/topology.json`,
then run `herdr_sync.py status`.

## 8. Stop the watcher from prompting itself

```sh
python3 <plugin>/skills/herdr-fleet/scripts/fleet.py provision
```

This copies the scripts to `~/.config/herdr-mgr/bin/` and prints lines like
`Bash(python3 /…/hc-act.py:*)`. **(you)** Add them to your Claude Code permission
allowlist (`/permissions`), so the watching session can act without asking you about
its own commands. Run `provision` again after each plugin update.

## Restarting agents

"restart server1/t3" runs `hc-restart.sh`. It only restarts an agent that is idle. It
types `/exit`, reads the resume command the agent prints on exit, and starts a fresh
terminal that continues the same conversation. Some agents show a first-run question
after a restart (for example "trust this folder?"). **(you)** Answer those yourself.

## Troubleshooting

| Problem | Fix |
|---|---|
| `hc is not answering` | The Herdr app or core isn't running: open the app, or `hc server start`. |
| `unknown agent 'x'` | Use the address from `hc-act.py ls`, or the exact name shown there. |
| Many agents suddenly missing | Usually a Wi-Fi or VPN change. Check `hc machine ls`; agents on other machines keep running. |
| ssh asks for a password after a reboot | **(you)** Add your key back to the ssh agent (`ssh-add …`). |
| `WARN: Both backends look active` | You moved to the app but the old herdr mirror daemon is still loaded. Decide which one you use; `herdr_sync.py uninstall` stops the mirror. |
