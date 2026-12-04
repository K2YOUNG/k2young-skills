# herdr bridge backend (terminal herdr + ssh)

Use this backend when agents run in the terminal multiplexer `herdr` rather than in hc
terminals. Everything goes through `scripts/herdr_sync.py <cmd>`, driven by
`$HERDR_MGR_HOME/topology.json` (default `~/.config/herdr-mgr/`). Run
`herdr_sync.py schema` to see the format.

> Before building an ssh bridge, check whether you need one. herdr 0.9+ can reach other
> machines natively (`herdr machine add`, `herdr --machine <m> <command>`), and the
> Herdr desktop app with `hc` covers multi-machine fleets directly (see SKILL.md). The
> bridge is for setups that already run persistent agents inside herdr sessions on ssh
> hosts and want them in the local agents tab.

## Two topology shapes (they can coexist)

- **Local-only**: several agents in panes on one herdr server, no ssh. Set
  `local_agents` and leave `remotes: []`.
- **Remote bridge**: agents run persistently in herdr on ssh hosts. A status mirror
  reports each remote agent's state onto a matching local pane, and an attach view
  streams each remote agent into that pane.

## First run

1. `herdr status` to confirm herdr is installed. If it is missing, install it from
   https://herdr.dev (ask the user before running a network install script). Then run
   `herdr integration install claude` (or `codex`, …) on **every** host that runs
   agents, so herdr can detect `working` / `blocked` / `done`.
2. Discover, read-only: `herdr session list`, `herdr workspace list`, `herdr pane list`.
   For remotes: `ssh <host> 'herdr session list'` and
   `ssh <host> 'herdr --session <s> pane list'`.
3. Give every agent pane a label (`herdr pane rename <pane_id> <label>`). Everything here
   works by label because pane numbers change when panes close.
4. `herdr_sync.py init` writes a local-only template. Fill in `local_agents` (and
   `remotes` if any), then run `herdr_sync.py status`.
5. Save a short memory of the topology for later sessions. `topology.json` stays the
   source of truth that the tool reads.

## Commands

| Intent | Command |
|---|---|
| Is everything up? | `status` (always finish revive/install with it) |
| Bring panes/agents back | `revive` (idempotent: starts remote servers, labelled panes, `resume_cmd`, local layout, attach views; also restarts local agents in a hybrid topology) |
| Self-healing mirror | `install` (launchd / systemd-user); `uninstall` to stop it |
| Group agents into workspaces | `spaces`, `assign <agent> <space>` (moves a live pane without killing it) |
| Read / message an agent | `read <agent> [N]`, `send <agent> "<text>"`, `nudge <agent>` |
| Permission prompts | `pending`, `approve`, `deny`, `dismiss`, `mode`, `note` |
| Watch | `watch` under the Monitor tool (`BLOCKED:`, `NUDGED:`, `STALLED:` lines) |

`send` and `nudge` use `herdr agent prompt` (herdr ≥ 0.8 has no `agent send`; calling
it prints usage and exits 0, so it fails silently). When `agent prompt` is rejected,
they fall back to `pane send-text` + Enter.

## Guardrails specific to the bridge

- Never send keys or `pane run` into a local **attach-view** pane while it is attached:
  the keystrokes go straight into the live remote agent. To restart a stuck attach loop,
  `pkill -f attach-herdr-agent.sh` (and any orphaned `ssh … agent attach` children),
  then `pane run` once the pane is back at a shell.
- Do not run `mirror` in the foreground. It is daemon-managed; use `status` to check it.
- If a remote is UNREACHABLE, tell the user and do not retry in a loop. Re-running
  `revive` once the host answers restores everything.
- After a full remote server restart, herdr restores the workspace shape with fresh
  shells. Watch for duplicate workspaces and close the extras.
- The mirror's remote polling loops (`while true; do herdr pane list; …`) can be
  orphaned on remotes over time. They are harmless; clear them with
  `pkill -f "while true; do herdr"` on that host.
- Some panes swallow keystrokes. If `send-keys` returns ok but nothing arrives, find the
  agent's PID, stop it, and let `revive` restart it with its `resume_cmd`.
- After updating the skill, re-run `install` (or `fleet.py provision`) so the daemon and
  the allowlisted copies run the new code.

## Reference

herdr CLI: https://herdr.dev/docs/cli-reference/ · persistence & remote:
https://herdr.dev/docs/persistence-remote/ · agents: https://herdr.dev/docs/agents/
