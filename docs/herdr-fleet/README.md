# herdr-fleet

A skill, **herdr-fleet**, in the k2young Claude Code plugin, for running many coding agents on
many machines with [Herdr](https://herdr.dev). From one Claude Code session you can list
every agent, read their screens, message them, judge their permission prompts against
your own policy, nudge stalled agents, get woken up when something goes wrong, and
restart an agent while it resumes the same conversation.

It works with Claude Code, Codex, Copilot CLI and Antigravity agents, on both ways of
running Herdr:

| Backend | What it is |
|---|---|
| **hc** | Terminals run by herdr-core, the engine of the Herdr desktop app. Other machines are added with `hc machine add`. |
| **herdr bridge** | Panes in the terminal `herdr`, with agents on ssh hosts mirrored into the local agents tab. |

The skill checks which one you use before doing anything.

여러 서버에서 돌아가는 코딩 에이전트를 Claude Code 한 곳에서 관리하는 Herdr용 스킬입니다(k2young 플러그인에 포함). 한국어 안내는 [GUIDE.ko.md](GUIDE.ko.md)에 있습니다.

New here? Read the step-by-step guide: [English](GUIDE.md) · [한국어](GUIDE.ko.md)

Or let your coding agent do it. Paste this into Claude Code:

```
Follow https://github.com/K2YOUNG/k2young-skills/blob/main/docs/herdr-fleet/GUIDE.md to install and set up the herdr-fleet skill for me. Run the commands yourself, and stop and tell me whenever I need to do something.
```

## Install

```
claude plugin marketplace add K2YOUNG/k2young-skills
claude plugin install k2young@k2young
```

Restart Claude Code, then run `/k2young:herdr-fleet` (or just say "check my agents").

**All my skills in one install:** `k2young@k2young` gives every skill in [K2YOUNG/k2young-skills](https://github.com/K2YOUNG/k2young-skills), and one update keeps them all current. Coming from an older install? See the [main README](../../README.md).

`k2young@k2young` 하나만 설치하면 [K2YOUNG/k2young-skills](https://github.com/K2YOUNG/k2young-skills)의 스킬이 모두 설치됩니다. 예전 설치에서 옮겨 오는 방법은 [메인 README](../../README.md)를 보세요.

## Requirements

- **Claude Code**, with Python 3.8+ and bash on the machine you control the fleet from.
- **Herdr**: the desktop app with `hc` on `PATH`, or the terminal `herdr`, or both.
  Only the controlling machine needs the k2young plugin. Remote machines only need Herdr and
  the agents themselves.

## Safety defaults

- Starts in **dryrun**: decisions are written to a log and nothing is sent to an agent
  until you switch to `live`.
- Approving always picks the plain "Yes", never "Yes, and don't ask again" or "Yes to
  all", so future prompts still reach the watcher.
- Nothing is ever auto-denied. A prompt your policy doesn't cover is left waiting for you.
- Messages go only to idle agents with an empty input box, so a draft you are typing is
  never overwritten.
- A restart only happens when the agent is idle and its exit is confirmed on screen.
- Your policy, mode, logs and config live in `~/.config/herdr-mgr/` (change it with
  `HERDR_MGR_HOME`), never inside the plugin folder.

## Layout

```
plugins/k2young/skills/herdr-fleet/
  SKILL.md               the workflow Claude follows
  scripts/fleet.py       doctor (which backend? what's running?), provision, policy
  scripts/hc-*.py|sh     hc backend: act, watch, restart
  scripts/herdr_*        herdr bridge: status, revive, mirror daemon, watch, actions
  references/            hc field notes, the ssh bridge, a permission-policy template
```

Test the watcher's logic without Herdr: `python3 plugins/k2young/skills/herdr-fleet/scripts/hc-watch.py --selftest`

## License

MIT, see [LICENSE](../../LICENSE). The herdr bridge scripts are derived from the MIT-licensed `herdr`
skill of the alin-skills collection.
