#!/usr/bin/env python3
"""fleet.py — entry point for the herdr-fleet skill.

  fleet.py doctor      read-only: which backend to use (hc or herdr bridge), what is
                       installed, what is running, and conflicts to fix first
  fleet.py provision   copy the scripts to $HERDR_MGR_HOME/bin (a path that survives
                       skill updates) and print the Bash allowlist entries for them
  fleet.py policy      copy the permission-policy template to $HERDR_MGR_HOME if missing

State dir: $HERDR_MGR_HOME (default ~/.config/herdr-mgr), shared by both backends.
"""
import json
import os
import platform
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SKILL = os.path.dirname(HERE)
STATE = os.environ.get("HERDR_MGR_HOME") or os.path.expanduser("~/.config/herdr-mgr")
DAEMON_LABEL = "dev.herdr.mgr-mirror"
SCRIPTS = ["hcmgr.py", "hc-act.py", "hc-watch.py", "hc-restart.sh",
           "herdr_sync.py", "herdr-act.sh", "attach-herdr-agent.sh"]


def sh(args, timeout=20):
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout.strip(), p.stderr.strip()
    except FileNotFoundError:
        return 127, "", "not found"
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"


def first_line(s):
    return (s or "").splitlines()[0] if s else ""


def mirror_daemon_loaded():
    if platform.system() == "Darwin":
        rc, out, _ = sh(["launchctl", "list"])
        return DAEMON_LABEL in out
    if platform.system() == "Linux":
        rc, out, _ = sh(["systemctl", "--user", "is-active", DAEMON_LABEL + ".service"])
        return out == "active"
    return False


def doctor():
    ok = lambda b: "ok " if b else "-- "
    warn = []
    print("herdr-fleet doctor (read-only)\n")

    # --- hc backend (herdr-core / Herdr desktop app) ---
    hc = shutil.which("hc")
    hc_ver = first_line(sh(["hc", "--version"])[1]) if hc else ""
    terms = machines = None
    if hc:
        rc, out, _ = sh(["hc", "ls", "--json"])
        if rc == 0:
            try:
                terms = json.loads(out).get("terminals", [])
            except Exception:
                terms = None
        rc, out, _ = sh(["hc", "machine", "ls", "--json"])
        if rc == 0:
            try:
                machines = json.loads(out).get("machines", [])
            except Exception:
                machines = None
    app = shutil.which("herdr-app")
    print("hc backend (herdr-core, used by the Herdr desktop app)")
    print(f"  {ok(hc)}hc on PATH          {hc or 'missing'} {hc_ver}")
    print(f"  {ok(terms is not None)}hc core answering   " + (f"{len(terms)} live terminals" if terms is not None else "no (start it: hc server start)"))
    if machines is not None:
        desc = ", ".join(f"{m.get('name')}={m.get('state')}" for m in machines) or "none (local only)"
        print(f"  {ok(True)}machines            {desc}")
    print(f"  {ok(app)}herdr-app on PATH   {app or 'missing (optional: the desktop app CLI)'}")

    # --- herdr bridge backend (terminal herdr + ssh) ---
    herdr = shutil.which("herdr")
    herdr_ver = first_line(sh(["herdr", "--version"])[1]) if herdr else ""
    topo = os.path.join(STATE, "topology.json")
    daemon = mirror_daemon_loaded()
    print("\nherdr bridge backend (terminal herdr + ssh mirror)")
    print(f"  {ok(herdr)}herdr on PATH       {herdr or 'missing'} {herdr_ver}")
    print(f"  {ok(os.path.exists(topo))}topology.json       {topo if os.path.exists(topo) else 'none'}")
    print(f"  {ok(daemon)}mirror daemon       {'loaded' if daemon else 'not loaded'}")

    # --- shared state ---
    mode_f = os.path.join(STATE, "permission-mode")
    try:
        mode = open(mode_f).read().strip() or "dryrun"
    except FileNotFoundError:
        mode = "dryrun"
    pol = os.path.join(STATE, "permission-policy.md")
    print(f"\nshared state ({STATE})")
    print(f"  {ok(True)}permission mode     {mode}")
    print(f"  {ok(os.path.exists(pol))}policy file         {pol if os.path.exists(pol) else 'missing (run: fleet.py policy)'}")
    me = os.environ.get("HC_TERMINAL_ID") or ("(herdr pane)" if os.environ.get("HERDR_ENV") == "1" else None)
    print(f"  {ok(me)}this session        " + (f"runs in {me} (excluded from watching)" if me else "not inside an hc terminal or herdr pane"))

    # --- verdict ---
    hc_ready = terms is not None
    bridge_ready = bool(herdr) and os.path.exists(topo)
    if hc_ready and daemon:
        warn.append("Both backends look active: the herdr mirror daemon is loaded while hc is in use. "
                    "Pick one. If you moved to hc, stop the mirror with `herdr_sync.py uninstall` "
                    "(ask the user first).")
    if mode == "live" and not os.path.exists(pol):
        warn.append("Mode is live but there is no policy file; set `mode dryrun` until the policy exists.")
    if hc_ready:
        backend = "hc"
    elif bridge_ready:
        backend = "herdr-bridge"
    elif hc or herdr:
        backend = "setup-needed"
    else:
        backend = "none"
    print(f"\nBACKEND: {backend}")
    hints = {
        "hc": "use hc-act.py / hc-watch.py / hc-restart.sh (see SKILL.md, hc backend)",
        "herdr-bridge": "use herdr_sync.py (see references/herdr-bridge.md)",
        "setup-needed": "a CLI is installed but nothing is running or configured; see SKILL.md, first run",
        "none": "install herdr (https://herdr.dev) first; ask the user before running an install script",
    }
    print(f"  next: {hints[backend]}")
    for w in warn:
        print(f"WARN: {w}")
    return 0


def provision():
    dst = os.path.join(STATE, "bin")
    os.makedirs(dst, exist_ok=True)
    for f in SCRIPTS:
        src = os.path.join(HERE, f)
        if os.path.exists(src):
            shutil.copy2(src, os.path.join(dst, f))
            os.chmod(os.path.join(dst, f), 0o755)
    py = sys.executable or "python3"
    print(f"copied {len(SCRIPTS)} scripts to {dst}")
    print("Allowlist these in the watching session so it never prompts on its own commands:")
    for f in ("hc-act.py", "hc-watch.py", "herdr_sync.py"):
        print(f"  Bash({py} {os.path.join(dst, f)}:*)")
    for f in ("hc-restart.sh", "herdr-act.sh"):
        print(f"  Bash({os.path.join(dst, f)}:*)")
    print("Re-run `provision` after updating the skill so these copies stay current.")
    return 0


def policy():
    os.makedirs(STATE, exist_ok=True)
    dst = os.path.join(STATE, "permission-policy.md")
    if os.path.exists(dst):
        print(f"{dst} already exists; not overwriting.")
        return 0
    shutil.copy2(os.path.join(SKILL, "references", "permission-policy.template.md"), dst)
    print(f"wrote {dst}. Ask the user which project dir(s) are in scope and fill in <PROJECT_DIR>.")
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "doctor"
    fn = {"doctor": doctor, "provision": provision, "policy": policy}.get(cmd)
    if not fn:
        print(__doc__)
        sys.exit(2)
    sys.exit(fn())
