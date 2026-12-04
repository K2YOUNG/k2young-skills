#!/usr/bin/env python3
"""hcroute: talk to coding agents in the Herdr app (hc) by name.

The herdr rung of hybrid-agent-orchestrator, for machines whose agents live in the Herdr
desktop app. Python 3.8+, standard library only; Windows, macOS, Linux.

  hcroute.py ls [--json]
  hcroute.py read <agent> [--lines 80]
  hcroute.py send <agent> (--file F | TEXT...) [--queue]
  hcroute.py wait <agent> [--timeout 900]
  hcroute.py ask  <agent> (--file F | TEXT...) [--timeout 900] [--lines 120]

<agent> is an hc address (t7), an hc name, the agent name herdr-migrate gave it
(claude/codex/agy/copilot), a tab title, or an agent kind when only one such agent runs.

Exit codes: 0 ok, 2 usage, 3 not found / ambiguous, 4 timed out (still working),
5 busy (working; use --queue), 6 a message arrived for you, 9 blocked (needs the human),
11 the agent's program has finished.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

IS_WIN = os.name == "nt"
KIND = {"claude": {"claude-code", "claude"}, "codex": {"codex"}, "agy": {"antigravity", "agy"},
        "antigravity": {"antigravity", "agy"}, "copilot": {"copilot"}}
INLINE_MAX = 3500  # longer contracts are sent as "read this file"


def _home() -> Path:
    return Path(os.environ.get("HERDR_MIGRATE_FAKE_HOME") or Path.home())


def _state_file() -> Path:
    return Path(os.environ.get("HERDR_MIGRATE_HOME") or _home() / ".config" / "herdr-migrate") / "state.json"


def hc_bin() -> str:
    p = os.environ.get("HC_BIN") or shutil.which("hc")
    if not p and IS_WIN:
        la = os.environ.get("LOCALAPPDATA", "")
        for c in (Path(la) / "Programs" / "Herdr" / "hc.exe", Path(la) / "Programs" / "Herdr" / "bin" / "hc.exe"):
            if c.exists():
                p = str(c)
                break
    if not p:
        raise SystemExit("hc not found: install the Herdr app (it installs herdr-core / hc).")
    return p


def run(argv, timeout=60):
    kw = {"creationflags": 0x08000000} if IS_WIN else {}
    try:
        p = subprocess.run([str(a) for a in argv], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=timeout, **kw)
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        return 124, "", f"timed out after {timeout}s"
    except OSError as e:
        return 127, "", str(e)


def hc(*args, timeout=60):
    return run([hc_bin(), *args], timeout=timeout)


def hc_json(*args, timeout=60):
    rc, out, err = hc(*args, "--json", timeout=timeout)
    try:
        data = json.loads(out) if out.strip() else {}
    except ValueError:
        data = {}
    if rc != 0 and not data:
        try:
            data = json.loads(err)
        except ValueError:
            data = {"error": {"message": (err or out).strip()[:300]}}
    return rc, data


def terminals():
    rc, d = hc_json("ls")
    if rc != 0 and not isinstance(d, list):
        raise SystemExit(f"hc ls failed: {d}")
    return d if isinstance(d, list) else d.get("terminals", [])


def _tab(t) -> str:
    return (t.get("where") or "").split(" / ")[-1]


def resolve(name: str, terms=None):
    """Return the terminal dict for <name>, or raise SystemExit(3) with the candidates."""
    terms = terminals() if terms is None else terms
    live = [t for t in terms if t.get("state") != "finished"]
    me = os.environ.get("HC_TERMINAL_ID")
    n = name.lower()
    for t in terms:
        if t.get("address") == name:
            return t
    # Names herdr-migrate recorded: trust the address only if its label still says so.
    try:
        st = json.loads(_state_file().read_text(encoding="utf-8"))
        if not st.get("closed"):
            for m in st.get("agents", []):
                if m.get("name", "").lower() == n and m.get("terminal"):
                    rc, g = hc_json("get", m["terminal"], timeout=20)
                    if rc == 0 and (g.get("labels") or {}).get("fleet.name", "").lower() == n:
                        hit = next((t for t in live if t.get("address") == m["terminal"]), None)
                        if hit:
                            return hit
    except (OSError, ValueError):
        pass
    for test in (lambda t: (t.get("name") or "").lower() == n,
                 lambda t: _tab(t).lower() == n and t.get("address") != me,
                 lambda t: (t.get("agent") or "").lower() in KIND.get(n, set()) and t.get("address") != me):
        hits = [t for t in live if test(t)]
        if len(hits) > 1:  # local-only setups: prefer the one terminal on this machine
            local = [t for t in hits if "/" not in (t.get("address") or "")]
            hits = local if len(local) == 1 else hits
        if len(hits) == 1:
            return hits[0]
        if len(hits) > 1:
            raise SystemExit(f"'{name}' is ambiguous: " + ", ".join(
                f"{t.get('address')} ({_tab(t)})" for t in hits) + ". Use the address.")
    raise SystemExit(f"No agent called '{name}'. `hcroute.py ls` shows what is running.")


def _text(args) -> tuple[str, str | None]:
    if args.file:
        p = Path(args.file).expanduser().resolve()
        body = p.read_text(encoding="utf-8")
        if len(body) > INLINE_MAX:
            return (f"Read the delegation contract in {p.as_posix()} and follow it. "
                    f"Report back as it asks."), str(p)
        return body, str(p)
    body = " ".join(args.text or []).strip()
    if not body:
        raise SystemExit("Nothing to send: pass --file F or the text.")
    return body, None


def _guarded(extra, addr, text, queue, timeout=90):
    """Type only into an agent that is idle, or (with queue) working. Never into a prompt."""
    rc, d = hc_json("send", *extra, "--if", "idle", addr, text, timeout=timeout)
    msg = str((d.get("error") or {}).get("message", "")) if rc != 0 else ""
    if " is done, not idle" in msg:
        # `done` = its turn ended (agy reports it after every turn): as ready as idle.
        # Without --if, hc still refuses a blocked agent; only a status change in between could slip.
        rc, d = hc_json("send", *extra, addr, text, timeout=timeout)
    elif queue and " is working, not idle" in msg:
        rc, d = hc_json("send", *extra, "--if", "working", addr, text, timeout=timeout)
    return rc, d


def send(addr: str, text: str, queue=False):
    return _guarded([], addr, text, queue)


def _status(addr: str):
    rc, g = hc_json("get", addr, timeout=20)
    return g if rc == 0 else {}


def wait(addr: str, timeout=900.0):
    """Wait until the agent stops working. Returns (exit code, final dict)."""
    deadline = time.time() + timeout
    last = {}
    while True:
        left = deadline - time.time()
        if left <= 0:
            return 4, {**last, "final": "timeout (still working)"}
        rc, d = hc_json("wait", addr, "--timeout", str(int(min(left, 170)) or 1), timeout=int(min(left, 170)) + 30)
        last = d if isinstance(d, dict) else {}
        code, final = _final(last)
        if code is not None:
            return code, {**last, "final": final}


def _final(d):
    reason, status = d.get("reason"), d.get("status")
    if d.get("error"):
        return 3, f"error: {d['error'].get('message', d['error'])}"
    if reason == "message":
        return 6, "a message arrived for you; handle it, then wait again"
    if d.get("exit_code") is not None or reason in ("exit", "exited", "finished"):
        return 11, "program finished"
    if status == "blocked":
        return 9, "blocked: needs the human (permission/trust prompt)"
    if status == "error":
        return 0, "error reported by the agent; read its screen"
    if status in ("idle", "done"):
        return 0, status
    return None, None  # timeout check-in or still working


def ask(addr: str, text: str, timeout=900.0, lines=120, queue=False):
    """Send, wait for the turn it starts, return (code, info with the screen tail)."""
    rc, d = _guarded(["--wait", "--timeout", "170"], addr, text, queue, timeout=200)
    if rc != 0 and d.get("error"):
        return _send_error(rc, d), {"final": "not sent: " + explain(d), "screen": ""}
    code, final = _final(d if isinstance(d, dict) else {})
    if code is None:
        code, info = wait(addr, max(timeout - 170, 1))
        final = info.get("final")
    _, screen, _ = hc("read", addr, "--lines", str(lines), timeout=30)
    return code, {"final": final, "screen": screen}


def explain(d) -> str:
    msg = str((d.get("error") or {}).get("message", d))
    if "silent" in msg:
        return msg + ": it has not reported a status yet (startup, trust, login or update screen?). Look at its tab."
    if "working" in msg:
        return msg + " (add --queue to queue the message behind its current turn)"
    if "blocked" in msg:
        return msg + ": a prompt is waiting for the human. Ask the user to answer it in that tab."
    return msg


def _send_error(rc, d):
    kind = (d.get("error") or {}).get("kind", "")
    if "blocked" in kind or rc == 9:
        return 9
    if "status" in kind or rc == 10:
        return 5
    if rc == 11 or "finished" in kind:
        return 11
    return 3


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            pass
    ap = argparse.ArgumentParser(prog="hcroute.py", description="Talk to agents in the Herdr app by name.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("ls")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("read")
    p.add_argument("agent")
    p.add_argument("--lines", type=int, default=80)
    for name in ("send", "ask"):
        p = sub.add_parser(name)
        p.add_argument("agent")
        p.add_argument("text", nargs="*")
        p.add_argument("--file")
        p.add_argument("--queue", action="store_true",
                       help="if it is working, queue the message behind its turn (never types into a prompt)")
        if name == "ask":
            p.add_argument("--timeout", type=float, default=900)
            p.add_argument("--lines", type=int, default=120)
    p = sub.add_parser("wait")
    p.add_argument("agent")
    p.add_argument("--timeout", type=float, default=900)
    a, extra = ap.parse_known_args(argv)
    if extra and a.cmd in ("send", "ask") and not any(x.startswith("-") for x in extra):
        a.text = (a.text or []) + extra  # text given after an option: `send agy --queue hello`
    elif extra:
        ap.error(f"unrecognized arguments: {' '.join(extra)}")

    if a.cmd == "ls":
        terms = terminals()
        me = os.environ.get("HC_TERMINAL_ID")
        rows = [t for t in terms if t.get("state") != "finished" and (t.get("status") or t.get("name"))]
        if a.json:
            print(json.dumps(rows, indent=2))
            return 0
        for t in rows:
            mark = "  (you)" if t.get("address") == me else ""
            print(f"{t.get('address', ''):14} {t.get('name') or '-':16} {t.get('agent') or '-':12} "
                  f"{t.get('status') or '-':8} {t.get('where') or ''}{mark}")
        return 0

    t = resolve(a.agent)
    addr = t["address"]
    if a.cmd == "read":
        rc, out, err = hc("read", addr, "--lines", str(a.lines), timeout=30)
        print(out if rc == 0 else err)
        return 0 if rc == 0 else 3
    if a.cmd == "wait":
        code, info = wait(addr, a.timeout)
        print(f"{addr} ({_tab(t)}): {info.get('final')}")
        return code
    text, path = _text(a)
    if t.get("status") == "blocked":
        print(f"{addr} ({_tab(t)}) is BLOCKED on a prompt for the human. Not sending. "
              f"Ask the user to answer it in the {_tab(t)} tab.")
        return 9
    if a.cmd == "send":
        rc, d = send(addr, text, a.queue)
        if rc != 0:
            print(f"not sent: {explain(d)}")
            return _send_error(rc, d)
        print(f"sent to {addr} ({_tab(t)})" + (f" [contract: {path}]" if path else ""))
        return 0
    code, info = ask(addr, text, a.timeout, a.lines, a.queue)
    print(f"--- {addr} ({_tab(t)}): {info.get('final')} ---")
    print(info.get("screen", "").rstrip())
    return code


if __name__ == "__main__":
    sys.exit(main())
