# hc backend: field notes

`hc` is the CLI of herdr-core, the engine behind the Herdr desktop app. It is not the
older terminal `herdr`. For exact command syntax, the installed binary is the authority:
`hc --help`, `hc <command> --help`, and `hc --skill` (the full manual). For window and
space layout in the app, use `herdr-app --skill`. This file covers only what you learn
by running a multi-machine fleet, which neither manual says.

## Addresses and names

- A terminal is `t7` on the local core and `<machine>/t7` on an added machine.
  Addresses change when a terminal is replaced, so look them up again after any restart.
- `where` is a free label (`hc run --label where="box1 / reviewer"`). hc-act.py and
  hc-watch.py accept the address, the full `where` label, the part after ` / `
  (`reviewer`), or the hc `--name`.
- `$HC_TERMINAL_ID` is the address of the terminal you are running in. hc-watch.py
  skips it, so the orchestrator never reports on itself.

## Talking to agents: send vs keys

- `hc send <t> "<text>"` pastes the text and presses Enter. If notes are on (the
  default), the agent receives it as a **tagged peer message** (`<hc from=…>`). It reads
  that as a message from another agent, not as typed input.
- So `hc send <t> "/exit"` does **not** exit Claude Code: the agent just replies.
  Slash commands and menu choices go through `hc keys`, one key per argument:
  `hc keys <t> / e x i t enter`, `hc keys <t> 1 enter`, `hc keys <t> esc`.
- Agents do not accept roles or permissions relayed by another agent. If the user wants
  to give an agent a standing role, the user has to type it in that agent's own tab.
- `hc-act.py send` refuses unless the agent is idle/done and its input box is empty,
  so it never overwrites a draft the user is typing.

## Parents and children

- A terminal you start is your child and **ends when you end**, unless you start it
  with `--outlive-parent`.
- A remote core may only reach local terminals that started its own terminals. A child
  on a remote machine can `hc send` its parent; a parentless one cannot reach you at all.
- Terminals on the same machine can `hc send` each other freely.
- The parent address goes stale when the orchestrator moves to a new terminal.

Two working layouts:

| Layout | Start agents with | Results come back by | Trade-off |
|---|---|---|---|
| Hub | `--outlive-parent --no-notify` | the agent runs `hc send <parent>` | breaks if the orchestrator's terminal changes |
| Pull | `--no-parent` | you run `hc send`, then `hc wait`, then `hc read` | agents cannot start a conversation with you |

`hc-restart.sh` uses pull by default (`PARENT=none`); set `PARENT=outlive` for hub.

## Machines

- Add a machine with `hc machine add <ssh-target> --name <n> --install` (`--install`
  copies hc over without asking). Check them with `hc machine ls`.
- If hc must live under a custom prefix on the remote (a shared account, a cluster
  node), register it through a wrapper with `--via`:

  ```sh
  #!/bin/sh
  # via-wrapper.sh: run the given shell line on the node with hc's state kept under ~/myprefix
  exec ssh -o BatchMode=yes -o ServerAliveInterval=15 <ssh-target> \
    "export PATH=\$HOME/myprefix/bin:\$PATH XDG_STATE_HOME=\$HOME/myprefix/hc-state XDG_RUNTIME_DIR=\$HOME/myprefix/hc-run; $1"
  ```

  `hc machine add --via /path/to/via-wrapper.sh --name <n>`
- **Batch/Slurm nodes:** a core started inside a job dies when the job ends. Next time,
  ssh may land on a different node, with stale sockets left in the state dir. Fix: move
  the old `hc-run/herdr-core/*.sock` and `hc-state/herdr-core/default` aside, then run
  `hc machine update <n>` or `hc machine rm <n>` + `hc machine add …`, and recreate the
  app space.
- When the controlling laptop changes networks (Wi-Fi, VPN), machine links flap and many
  terminals vanish from `hc ls` at once. The agents on remote cores keep running.
  hc-watch.py reports this as one `LINK:` line rather than a wave of `EXITED`.
- If ssh starts asking for passwords after a reboot, the ssh agent has lost its key.
  The user must re-add it themselves (`ssh-add …`).

## Restarting and resuming agents

- Take the resume id from the agent's **own exit line**
  (`Resume this session with: claude --resume <id>`, `codex resume <id>`,
  `copilot --resume=<id>`, `agy --conversation=<id>`). The id in the launch command
  can be stale. `hc-restart.sh` does this.
- Never fall back to `claude --continue` when several agents share one working
  directory. They would all resume the same conversation.
- Some agents stop at a first-run dialog after a restart, for example Claude Code's
  "trust this folder?". Only the user answers those. Codex may offer a self-update: skip
  it with `esc`.
- `hc-restart.sh` does not recognise every CLI's exit text. If it says "exit not
  confirmed" but the agent did exit, read the screen and finish by hand.

## Watching

- Run `hc-watch.py` under the Monitor tool. The Monitor tool stops after at most 30
  minutes; when it does, start it again.
- `--once` prints the baseline and exits. `--selftest` checks the transition logic
  without touching hc.
- Event lines: `BLOCKED`, `STILL BLOCKED` (repeats every `blocked_repeat_sec`), `ERROR`,
  `STALLED` (working with no status or turn change for `stall_sec`), `NUDGED`,
  `EXITED` (only after hc confirms the terminal is gone), `LINK`, `MACHINE`.
