#!/usr/bin/env python3
"""hc-watch: event-style watcher for the agents in the Herdr app (hc based).

Run it under the Monitor tool: it prints ONE line only when something needs attention
(newly BLOCKED, ERROR, STALLED, EXITED, machine up/down). Each line is a wake-up.
Judging and acting is done by the orchestrator with hc-act.py (static subcommands).

    python3 hc-watch.py            # watch forever
    python3 hc-watch.py --once     # print the baseline and exit
    python3 hc-watch.py --selftest # transition-logic tests, no hc needed

Config (optional): $HERDR_MGR_HOME/hc-watch.json (default ~/.config/herdr-mgr/)
keys: ignore, poll_sec, stall_sec, blocked_repeat_sec, missing_polls, bulk_min, link_stable_sec, nudge
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import hcmgr  # noqa: E402


def scoped(terms, cfg, orch):
    ign = {x.lower() for x in cfg.get("ignore", [])}
    out = []
    for t in terms:
        if not hcmgr.is_agent(t) or t.get("state") not in (None, "live"):
            continue
        keys = {t["address"].lower(), (t.get("where") or "").lower(), hcmgr.short_name(t).lower()}
        if t["address"] == orch or keys & ign:
            continue
        out.append(t)
    return out


def step(state, terms, now, cfg, orch, reader, first=False, down=(), confirm=lambda a: 'exited', meta=None):
    """Pure transition logic. state: addr -> dict. down: names of machines not connected. Returns (events, nudges)."""
    events, nudges = [], []
    seen = set()
    for t in scoped(terms, cfg, orch):
        a = t["address"]
        seen.add(a)
        st, turn = t.get("status"), t.get("turn")
        lab = f"{hcmgr.label_of(t)} ({a})"
        s = state.get(a)
        if s is None:
            s = state[a] = {"status": st, "turn": turn, "since": now, "blocked_at": None, "stall_at": None, "nudges": 0,
                            "missing": 0, "lab": lab}
            if st == "blocked":
                s["blocked_at"] = now
                events.append(f"BLOCKED{' (at start)' if first else ' (new agent)'}: {lab} | {hcmgr.excerpt(reader(a))}")
            continue
        changed = (st != s["status"]) or (turn != s["turn"])
        if changed:
            s["since"], s["stall_at"] = now, None
        if st != s["status"]:
            if st == "blocked":
                s["blocked_at"] = now
                events.append(f"BLOCKED: {lab} | {hcmgr.excerpt(reader(a))}")
            elif st == "error":
                events.append(f"ERROR: {lab} | {hcmgr.excerpt(reader(a), n=4)}")
            if s["status"] == "blocked" and st != "blocked":
                s["blocked_at"] = None
            if st != "working":
                s["nudges"] = 0
        elif st == "blocked" and s["blocked_at"] is not None and now - s["blocked_at"] >= cfg["blocked_repeat_sec"]:
            s["blocked_at"] = now
            events.append(f"STILL BLOCKED: {lab} | {hcmgr.excerpt(reader(a), n=4)}")
        if st == "working" and not changed:
            idle_for = now - s["since"]
            nz = cfg["nudge"]
            if nz.get("enabled") and idle_for >= nz.get("after_sec", cfg["stall_sec"]) and s["nudges"] < nz.get("max", 2) \
                    and (s["stall_at"] is None or now - s["stall_at"] >= nz.get("after_sec", cfg["stall_sec"])):
                s["nudges"] += 1
                s["stall_at"] = now
                nudges.append((a, nz.get("text") or hcmgr.DEFAULT_NUDGE))
                events.append(f"NUDGED ({s['nudges']}/{nz.get('max', 2)}): {lab} | working {int(idle_for / 60)} min without change")
            elif idle_for >= cfg["stall_sec"] and (s["stall_at"] is None or now - s["stall_at"] >= cfg["stall_sec"]):
                s["stall_at"] = now
                events.append(f"STALLED: {lab} | working {int(idle_for / 60)} min without a status or turn change")
        s["status"], s["turn"] = st, turn
    meta = meta if meta is not None else {}
    need = cfg.get("missing_polls", 3)
    cands = []
    for a in list(state):
        if a in seen:
            state[a]["missing"] = 0
            continue
        s = state[a]
        machine = a.split("/")[0] if "/" in a else None
        if machine and machine in down:        # machine is down/reconnecting: the MACHINE event covers it
            s["missing"] = 0
            continue
        s["missing"] = s.get("missing", 0) + 1
        if s["missing"] >= need:
            cands.append(a)
    if len(cands) >= cfg.get("bulk_min", 3):   # many agents vanish at once = a link/network problem, not many exits
        meta.setdefault("link_since", now)
        if not meta.get("link") and now - meta["link_since"] >= cfg.get("link_stable_sec", 60):
            meta["link"] = True
            events.append(f"LINK: {len(cands)} agent terminals not visible for {int(now - meta['link_since'])}s (network/VPN or hc link?); NOT treating them as exited")
        for a in cands:
            state[a]["missing"] = need - 1
    else:
        meta.pop("link_since", None)
        if meta.get("link"):
            meta["link"] = False
            events.append("LINK: agent terminals visible again")
        for a in cands:
            if confirm(a) == "exited":         # ask hc directly; errors/timeouts mean 'unknown', not 'exited'
                lab = state[a].get("lab", a)
                del state[a]
                events.append(f"EXITED: {lab} | confirmed not live ({need} polls missing)")
            else:
                state[a]["missing"] = need - 1
    return events, nudges


def machine_events(prev, machines, pend=None, now=None, stable=45):
    """Report a machine state change only after it has stayed the same for `stable` seconds."""
    pend = pend if pend is not None else {}
    now = time.time() if now is None else now
    ev = []
    for m in machines:
        n, st = m["name"], m.get("state")
        if n not in prev:
            prev[n] = st
            continue
        if st == prev[n]:
            pend.pop(n, None)
            continue
        if pend.get(n, (None, 0))[0] != st:
            pend[n] = (st, now)
        elif now - pend[n][1] >= stable:
            ev.append(f"MACHINE: {n} {prev[n]} -> {st} {m.get('why', '')[:100]}".rstrip())
            prev[n] = st
            pend.pop(n, None)
    return ev


def confirm_exited(addr):
    """'exited' only if hc positively says the terminal is finished/gone; errors/timeouts => 'unknown'."""
    rc, out = hcmgr.run_hc(["get", addr, "--json"], timeout=20)
    if rc == 0:
        try:
            return "exited" if json.loads(out).get("state") != "live" else "live"
        except Exception:
            return "unknown"
    return "exited" if ("not_found" in out or "no terminal" in out) else "unknown"


def main():
    cfg = hcmgr.load_config()
    orch = os.environ.get("HC_TERMINAL_ID")
    once = "--once" in sys.argv
    state, mprev, mpend, meta, first = {}, {}, {}, {}, True
    machines = hcmgr.list_machines() or []
    machine_events(mprev, machines, mpend)
    print(f"hc-watch: watching (poll {cfg['poll_sec']}s, stall {cfg['stall_sec']}s, mode {hcmgr.get_mode()}, ignoring {orch})", flush=True)
    while True:
        terms = hcmgr.list_terminals()
        if terms is None:  # hc/core hiccup: stay quiet, retry
            time.sleep(cfg["poll_sec"])
            continue
        ms = hcmgr.list_machines()
        down = {m["name"] for m in ms if m.get("state") != "connected"} if ms else set()
        events, nudges = step(state, terms, time.time(), cfg, orch, hcmgr.read_screen, first=first, down=down, confirm=confirm_exited, meta=meta)
        if ms is not None:
            events += machine_events(mprev, ms, mpend)
        for line in events:
            print(line, flush=True)
        if hcmgr.get_mode() == "live":
            for addr, text in nudges:
                hcmgr.run_hc(["send", addr, text])
                hcmgr.log_decision(addr, "NUDGED", text)
        if first:
            kinds = ", ".join(sorted({str(v["status"]) for v in state.values()}))
            print(f"hc-watch: baseline {len(state)} agents (statuses: {kinds})", flush=True)
            first = False
            if once:
                return
        time.sleep(cfg["poll_sec"])


def selftest():
    cfg = hcmgr.load_config()
    cfg["stall_sec"], cfg["blocked_repeat_sec"], cfg["link_stable_sec"] = 100, 50, 0
    cfg["nudge"] = {"enabled": False, "after_sec": 100, "max": 2, "text": "x"}
    rd = lambda a: "Do you want to proceed?\n 1. Yes\n 2. Yes, and don't ask again\n 3. No\n"
    T = lambda a, st, turn=0, agent="claude-code": {"address": a, "agent": agent, "status": st, "turn": turn, "state": "live", "where": f"box1 / {a}"}
    state = {}
    ev, _ = step(state, [T("box1/t1", "idle"), T("box1/t2", "blocked"), T("t5", "working"), {"address": "box1/t9", "agent": "bash", "state": "live"}], 0, cfg, "t5", rd, first=True)
    assert len(ev) == 1 and ev[0].startswith("BLOCKED (at start)") and "box1/t2" in ev[0], ev
    assert "t5" not in state and "box1/t9" not in state, state            # orchestrator and shells ignored
    ev, _ = step(state, [T("box1/t1", "blocked"), T("box1/t2", "blocked")], 10, cfg, "t5", rd)
    assert len(ev) == 1 and ev[0].startswith("BLOCKED:") and "box1/t1" in ev[0] and "Yes" in ev[0], ev
    ev, _ = step(state, [T("box1/t1", "blocked"), T("box1/t2", "blocked")], 70, cfg, "t5", rd)
    assert sorted(e.split(":")[0] for e in ev) == ["STILL BLOCKED", "STILL BLOCKED"], ev   # repeat after 50s
    ev, _ = step(state, [T("box1/t1", "working", 1), T("box1/t2", "idle")], 80, cfg, "t5", rd)
    assert ev == [], ev                                                    # unblocked silently
    ev, _ = step(state, [T("box1/t1", "working", 1), T("box1/t2", "idle")], 150, cfg, "t5", rd)
    assert ev == [], ev                                                    # working 70s < stall 100s
    ev, _ = step(state, [T("box1/t1", "working", 1), T("box1/t2", "idle")], 190, cfg, "t5", rd)
    assert len(ev) == 1 and ev[0].startswith("STALLED"), ev
    ev, _ = step(state, [T("box1/t1", "working", 1), T("box1/t2", "idle")], 250, cfg, "t5", rd)
    assert ev == [], ev                                                    # re-fire only every stall window
    ev, _ = step(state, [T("box1/t1", "working", 2), T("box1/t2", "error")], 260, cfg, "t5", rd)
    assert len(ev) == 1 and ev[0].startswith("ERROR") and "box1/t2" in ev[0], ev
    for k, now in enumerate((270, 275, 280)):                              # EXITED only after 3 missed polls in a row
        ev, _ = step(state, [T("box1/t1", "working", 2)], now, cfg, "t5", rd)
        assert (len(ev) == 1 and ev[0].startswith("EXITED") and "box1/t2" in ev[0]) if k == 2 else ev == [], (k, ev)
    st3 = {}                                                               # transient blip: missing 2 polls then back -> silent
    step(st3, [T("gpu1/t3", "idle")], 0, cfg, "t5", rd, first=True)
    for now in (5, 10):
        ev, _ = step(st3, [], now, cfg, "t5", rd)
        assert ev == [], ev
    ev, _ = step(st3, [T("gpu1/t3", "idle")], 15, cfg, "t5", rd)
    assert ev == [] and st3["gpu1/t3"]["missing"] == 0, (ev, st3)
    for now in (20, 25, 30, 35):                                           # machine down: terminals missing but covered by MACHINE event
        ev, _ = step(st3, [], now, cfg, "t5", rd, down={"gpu1"})
        assert ev == [] and "gpu1/t3" in st3, ev
    cfg["nudge"] = {"enabled": True, "after_sec": 100, "max": 2, "text": "ping"}
    state2 = {}
    step(state2, [T("home/t6", "working", 3)], 0, cfg, "t5", rd, first=True)
    ev, nd = step(state2, [T("home/t6", "working", 3)], 120, cfg, "t5", rd)
    assert nd == [("home/t6", "ping")] and ev[0].startswith("NUDGED (1/2)"), (ev, nd)
    ev, nd = step(state2, [T("home/t6", "working", 3)], 140, cfg, "t5", rd)
    assert nd == [] and ev == [], (ev, nd)
    mp, pe = {"box1": "connected", "gpu1": "connected"}, {}
    ms = [{"name": "box1", "state": "connected"}, {"name": "gpu1", "state": "unreachable", "why": "timeout"}]
    assert machine_events(mp, ms, pe, now=0) == []                       # first sight of a change: wait
    assert machine_events(mp, ms, pe, now=30) == []
    assert machine_events(mp, ms, pe, now=50) == ["MACHINE: gpu1 connected -> unreachable timeout"], "debounced report"
    assert machine_events(mp, [{"name": "gpu1", "state": "connecting"}], pe, now=60) == []   # blips stay silent
    assert machine_events(mp, [{"name": "gpu1", "state": "connected"}], pe, now=70) == []
    ts = lambda n: [T(f"box1/t{i}", "idle") for i in range(n)]
    stb, mt = {}, {}                                                      # bulk vanish = LINK problem, reported once
    step(stb, ts(5), 0, cfg, "t5", rd, first=True, meta=mt)
    for now in (5, 10):
        ev, _ = step(stb, [], now, cfg, "t5", rd, meta=mt)
        assert ev == [], ev
    ev, _ = step(stb, [], 15, cfg, "t5", rd, meta=mt)
    assert len(ev) == 1 and ev[0].startswith("LINK: 5"), ev
    ev, _ = step(stb, [], 20, cfg, "t5", rd, meta=mt)
    assert ev == [] and len(stb) == 5, (ev, len(stb))
    ev, _ = step(stb, ts(5), 25, cfg, "t5", rd, meta=mt)
    assert ev == ["LINK: agent terminals visible again"], ev
    s1 = {}                                                               # single missing but hc cannot confirm -> silent
    step(s1, [T("box1/t1", "idle")], 0, cfg, "t5", rd, first=True)
    for now in (5, 10, 15, 20):
        ev, _ = step(s1, [], now, cfg, "t5", rd, confirm=lambda a: "unknown")
        assert ev == [], ev
    assert "box1/t1" in s1
    cfg["link_stable_sec"] = 60                                           # short LINK blips (< 60 s) stay silent both ways
    sd, md = {}, {}
    step(sd, ts(4), 0, cfg, "t5", rd, first=True, meta=md)
    for now in (5, 10, 15, 30, 45):
        ev, _ = step(sd, [], now, cfg, "t5", rd, meta=md)
        assert ev == [], (now, ev)
    ev, _ = step(sd, ts(4), 50, cfg, "t5", rd, meta=md)
    assert ev == [] and not md.get("link"), (ev, md)
    for now in (100, 105, 110, 170):                                      # but a 60 s outage is reported, once
        ev, _ = step(sd, [], now, cfg, "t5", rd, meta=md)
    assert md.get("link") is True
    cfg["link_stable_sec"] = 0
    assert hcmgr.pick_option(rd(None), "approve") == "1" and hcmgr.pick_option(rd(None), "deny") == "3"
    assert hcmgr.pick_option("1. Yes, and don't ask again\n2. No", "approve") is None
    print("selftest OK")


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    else:
        try:
            main()
        except KeyboardInterrupt:
            pass
