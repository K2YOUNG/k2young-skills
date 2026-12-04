#!/usr/bin/env python3
"""Shared helpers for the hc-based herdr-app tooling (hc-watch.py, hc-act.py).

Replaces the parts of herdr_sync.py that talked to the old terminal herdr. Everything goes
through the `hc` CLI (local core + machines added with `hc machine add`).
State lives in $HERDR_MGR_HOME (default ~/.config/herdr-mgr/), shared with herdr_sync.py:
permission-mode, decisions.log, hc-watch.json, permission-policy.md.
"""
import json
import os
import re
import subprocess
import time

HOME = os.environ.get("HERDR_MGR_HOME") or os.path.expanduser("~/.config/herdr-mgr")
MODE_FILE = os.path.join(HOME, "permission-mode")      # same file herdr_sync.py used
DECISIONS_LOG = os.path.join(HOME, "decisions.log")
CONFIG_FILE = os.path.join(HOME, "hc-watch.json")
DEFAULT_NUDGE = "is everything going well? if there's a bug, fix it"

AGENT_KINDS = {"claude-code", "codex", "antigravity", "copilot"}

DEFAULT_CONFIG = {
    "ignore": [],            # addresses or `where` labels to leave out (the orchestrator is always ignored)
    "poll_sec": 5,
    "stall_sec": 1200,       # 'working' with no change for this long -> STALLED (re-fires every window)
    "blocked_repeat_sec": 600,
    "nudge": {"enabled": False, "after_sec": 1200, "max": 2, "text": DEFAULT_NUDGE},
}


def load_config():
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    try:
        user = json.load(open(CONFIG_FILE))
        for k, v in user.items():
            if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = v
    except FileNotFoundError:
        pass
    except Exception as e:  # bad config must never kill the watcher
        print(f"[hcmgr] config error ignored: {e}", flush=True)
    return cfg


def run_hc(args, timeout=30):
    """Run hc and return (rc, stdout). Never raises."""
    try:
        p = subprocess.run(["hc"] + list(args), capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout
    except Exception as e:  # hc missing / hung
        return 127, str(e)


def hc_json(args, timeout=30):
    rc, out = run_hc(list(args) + ["--json"], timeout=timeout)
    if rc != 0:
        return None
    try:
        return json.loads(out)
    except Exception:
        return None


def list_terminals():
    d = hc_json(["ls"])
    return None if d is None else d.get("terminals", [])


def list_machines():
    d = hc_json(["machine", "ls"])
    return None if d is None else d.get("machines", [])


def is_agent(t):
    return t.get("agent") in AGENT_KINDS or t.get("status") not in (None, "")


def label_of(t):
    return t.get("where") or t.get("name") or t.get("address")


def short_name(t):
    w = t.get("where") or ""
    return (w.split(" / ", 1)[1] if " / " in w else w) or t.get("name") or t.get("address")


def resolve(who, terminals):
    """who: address (t19, box1/t19) | `where` label | short name (builder) | hc name. Returns terminal or raises."""
    w = (who or "").strip()
    if not w:
        raise SystemExit("need an agent: address, label or short name")
    for t in terminals:
        if t["address"] == w:
            return t
    lw = w.lower()
    hits = [t for t in terminals if lw in {(t.get("where") or "").lower(), short_name(t).lower(), (t.get("name") or "").lower()}]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        known = [f"{t['address']}={short_name(t)}" for t in terminals if is_agent(t)]
        raise SystemExit(f"unknown agent '{who}'. known: {', '.join(known)}")
    raise SystemExit(f"'{who}' is ambiguous: {[t['address'] for t in hits]}; use the address")


def read_screen(addr, lines=40):
    rc, out = run_hc(["read", addr, "--lines", str(lines)], timeout=30)
    return out if rc == 0 else ""


def excerpt(text, n=8, width=420):
    rows = [r.strip() for r in text.splitlines() if r.strip() and not set(r.strip()) <= set("─━═-│┃╻╹▄▀ ")]
    s = " ⏎ ".join(rows[-n:])
    return s if len(s) <= width else "…" + s[-width:]


def parse_options(text):
    opts = []
    for line in text.splitlines():
        m = re.search(r"(\d+)\.\s+(.*\S)", line)
        if m:
            opts.append((m.group(1), m.group(2).strip()))
    return opts


def pick_option(text, want):
    """approve -> the plain 'Yes' (never "Yes, and don't ask again" / 'Yes to all'); deny -> plain 'No'."""
    for num, label in parse_options(text):
        ll = label.lower()
        if want == "approve" and ll.startswith("yes") and "don't ask" not in ll and "do not ask" not in ll and "all" not in ll:
            return num
        if want == "deny" and ll.startswith("no"):
            return num
    return None


def get_mode():
    try:
        return open(MODE_FILE).read().strip() or "dryrun"
    except FileNotFoundError:
        return "dryrun"


def set_mode(m):
    os.makedirs(HOME, exist_ok=True)
    open(MODE_FILE, "w").write(m + "\n")


def log_decision(who, verdict, reason):
    os.makedirs(HOME, exist_ok=True)
    with open(DECISIONS_LOG, "a") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} | {who} | {verdict} | {reason}\n")
