#!/usr/bin/env python3
"""hc-act: static action subcommands for the agents in the Herdr app (hc based).

Counterpart of herdr_sync.py's pending/approve/deny/dismiss/read/nudge/send/mode/note,
but for hc terminals. <who> = address (box1/t19), label ("box1 / builder") or short name (builder).

  hc-act.py ls                      agents: address, name, status, turn
  hc-act.py read <who> [lines]      screen + history (default 40 lines)
  hc-act.py pending                 every blocked agent with its prompt text
  hc-act.py approve <who>           pick the plain "Yes" (never "don't ask again"/"all")
  hc-act.py deny <who>              pick the plain "No"            (only when the user says so)
  hc-act.py dismiss <who>           press Escape (feedback nags, update prompts)
  hc-act.py nudge <who> [text]      send the idle-nudge text (tagged message)
  hc-act.py send <who> <text>       send a tagged message only if the agent is idle/done and its draft is empty
  hc-act.py mode [dryrun|live]      show/set the mode; approve/deny/dismiss/nudge only ACT in live mode
  hc-act.py note "<text>"           append a line to decisions.log

In dryrun mode, approve/deny/dismiss/nudge print what they WOULD do and log WOULD-* to decisions.log.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hcmgr  # noqa: E402


def terms():
    t = hcmgr.list_terminals()
    if t is None:
        raise SystemExit("hc is not answering (is the Herdr core running?)")
    return t


def cmd_ls(_):
    for t in terms():
        if hcmgr.is_agent(t):
            print(f"{t['address']:<18} {hcmgr.short_name(t):<18} {str(t.get('status') or '-'):<8} turn={t.get('turn')}  {t.get('agent')}")


def cmd_read(a):
    t = hcmgr.resolve(a[0] if a else "", terms())
    lines = a[1] if len(a) > 1 else "40"
    print(hcmgr.read_screen(t["address"], int(lines)).rstrip())


def cmd_pending(_):
    n = 0
    for t in terms():
        if hcmgr.is_agent(t) and t.get("status") == "blocked":
            n += 1
            screen = hcmgr.read_screen(t["address"], 30)
            opts = hcmgr.parse_options(screen)
            print(f"== {hcmgr.label_of(t)} ({t['address']}) BLOCKED")
            print(screen.rstrip()[-900:])
            if opts:
                print("   options:", "; ".join(f"{n_}={l}" for n_, l in opts), "| plain-yes ->", hcmgr.pick_option(screen, "approve"))
    if not n:
        print("no blocked agents")


def _act(who, verb, keys_fn):
    ts = terms()
    t = hcmgr.resolve(who, ts)
    addr, lab = t["address"], f"{hcmgr.label_of(t)} ({t['address']})"
    if verb in ("approve", "deny") and t.get("status") != "blocked":
        print(f"{lab} is not blocked (status={t.get('status')}); nothing to do")
        return
    screen = hcmgr.read_screen(addr, 60)
    keys = keys_fn(screen)
    if not keys:
        print(f"could not locate a '{verb}' option for {lab}; read it and act manually:\n{screen.rstrip()[-700:]}")
        return
    if hcmgr.get_mode() != "live":
        print(f"[dryrun] WOULD {verb} {lab}: keys {keys}")
        hcmgr.log_decision(hcmgr.short_name(t), f"WOULD-{verb.upper()}", f"keys {keys}; " + hcmgr.excerpt(screen, n=3, width=160))
        return
    rc, out = hcmgr.run_hc(["keys", addr] + keys)
    hcmgr.log_decision(hcmgr.short_name(t), verb.upper(), f"keys {keys}")
    print(f"{verb}: sent {keys} to {lab} (rc={rc}). VERIFY with `pending`.")


def cmd_approve(a):
    _act(a[0] if a else "", "approve", lambda s: (lambda n: [n, "enter"] if n else None)(hcmgr.pick_option(s, "approve")))


def cmd_deny(a):
    _act(a[0] if a else "", "deny", lambda s: (lambda n: [n, "enter"] if n else None)(hcmgr.pick_option(s, "deny")))


def cmd_dismiss(a):
    _act(a[0] if a else "", "dismiss", lambda s: ["esc"])


def cmd_nudge(a):
    t = hcmgr.resolve(a[0] if a else "", terms())
    text = " ".join(a[1:]) or hcmgr.load_config()["nudge"].get("text") or hcmgr.DEFAULT_NUDGE
    lab = f"{hcmgr.label_of(t)} ({t['address']})"
    if hcmgr.get_mode() != "live":
        print(f"[dryrun] WOULD nudge {lab}: {text!r}")
        hcmgr.log_decision(hcmgr.short_name(t), "WOULD-NUDGE", text)
        return
    rc, out = hcmgr.run_hc(["send", t["address"], text])
    hcmgr.log_decision(hcmgr.short_name(t), "NUDGED", text)
    print(f"nudge: sent to {lab} (rc={rc})")


def cmd_send(a):
    if len(a) < 2:
        raise SystemExit("usage: send <who> <text>")
    t = hcmgr.resolve(a[0], terms())
    lab = f"{hcmgr.label_of(t)} ({t['address']})"
    if t.get("status") not in ("idle", "done"):
        raise SystemExit(f"refusing: {lab} is {t.get('status')}, not idle/done")
    screen = hcmgr.read_screen(t["address"], 12)
    last = [r for r in screen.splitlines() if r.strip()]
    for r in last[-6:]:                       # a non-empty input box means an unsent draft
        s = r.strip()
        if s.startswith(("❯", ">", "›")) and len(s) > 1 and s[1:].strip():
            raise SystemExit(f"refusing: {lab} has an unsent draft: {s[:80]!r}")
    rc, out = hcmgr.run_hc(["send", t["address"], " ".join(a[1:])])
    print(f"sent to {lab} (rc={rc}): {out.strip()[:120]}")


def cmd_mode(a):
    if a and a[0] in ("dryrun", "live"):
        hcmgr.set_mode(a[0])
        print(f"permission mode set to {a[0]}")
    elif a:
        raise SystemExit("mode must be dryrun or live")
    else:
        print(f"permission mode: {hcmgr.get_mode()}   (change with: mode dryrun|live)")


def cmd_note(a):
    hcmgr.log_decision("note", "NOTE", " ".join(a))
    print("noted")


CMDS = {"ls": cmd_ls, "read": cmd_read, "pending": cmd_pending, "approve": cmd_approve, "deny": cmd_deny,
        "dismiss": cmd_dismiss, "nudge": cmd_nudge, "send": cmd_send, "mode": cmd_mode, "note": cmd_note}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in CMDS:
        print(__doc__)
        raise SystemExit(0 if len(sys.argv) < 2 else 2)
    CMDS[sys.argv[1]](sys.argv[2:])
