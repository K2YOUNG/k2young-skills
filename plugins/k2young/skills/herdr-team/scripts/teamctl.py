#!/usr/bin/env python3
"""teamctl: the team head's helper. It runs inside the head's own Herdr terminal, so the workers it starts
are the head's children in Herdr. Standard library only, Python 3.8+, macOS, Linux and Windows.

  teamctl up                 start missing workers, resume dead ones in their own conversation
  teamctl status             who is idle / working / blocked / gone
  teamctl job new "goal"     open a job folder (jobs/jN) and print its id
  teamctl job log JN "text"  append a line to the job's log           teamctl jobs   list jobs
  teamctl contract W JN T "task text"   the job message for worker W (send it to a Claude with SendMessage)
  teamctl send W JN T "task text"       send the job to a non-Claude worker through hmsg
  teamctl wait [W ...]       wait until those workers stop working (default: all), at most 10 minutes
  teamctl result W JN T [--if-changed]   full result or a session-scoped repeat check
  teamctl read W [lines]     the worker's screen
  teamctl fresh W [W ...]    after a worker's job is closed: its next job starts on an empty conversation
  teamctl ids                remember each worker's conversation id again (normally automatic)

Temporary workers, only when the team is overloaded and subagents cannot do the work (the head's CLAUDE.md has the rules):
  teamctl temp add TOOL MACHINE JN --why "why waiting and subagents cannot handle it"
                             start tmp-TOOL-MACHINE-N (claude, agy or copilot) for job JN
  teamctl temp ls            temporary workers, their job, age and status
  teamctl temp rm NAME ... | --job JN | --all  [--keep-session]
                             stop them and delete their conversations on their machine
  teamctl temp gc            remove temporary workers that already died

Transport: Claude <-> Claude with Claude Code's own messaging (SendMessage); every other pair with hmsg.
Results go to a file on the worker's machine; `teamctl result` reads it through Herdr (`hc file read`).
"""
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid

IS_WIN = os.name == "nt"
HERE = os.path.dirname(os.path.abspath(__file__))
ROSTER = os.path.join(HERE, "roster.json")
STATE = os.path.join(HERE, ".state.json")
JOBS = os.path.join(HERE, "jobs")
NO_WINDOW = 0x08000000 if IS_WIN else 0
SHELLS = {"bash", "zsh", "sh", "fish", "pwsh", "powershell", "cmd", "nu"}
AGY_CONV = ".gemini/antigravity-cli/conversations"


def die(msg):
    print(msg, file=sys.stderr)
    sys.exit(1)


def jload(p, default=None):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def jsave(p, obj):
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, ensure_ascii=False)
    os.replace(tmp, p)


def roster():
    r = jload(ROSTER) or die(f"No roster at {ROSTER}.")
    return r


def state():
    return jload(STATE, {}) or {}


def find_bin(name):
    p = shutil.which(name)
    if not p and IS_WIN:
        la = os.environ.get("LOCALAPPDATA", "")
        for c in (os.path.join(la, "Programs", "Herdr", f"{name}.exe"), os.path.join(la, "Programs", "Herdr", "bin", f"{name}.exe")):
            if os.path.exists(c):
                return c
    return p


def hc_bin():
    return os.environ.get("HC_BIN") or find_bin("hc") or "hc"


def run(argv, stdin=None, timeout=60):
    try:
        r = subprocess.run(argv, input=None if stdin is None else stdin.encode("utf-8"), capture_output=True,
                           timeout=timeout, creationflags=NO_WINDOW)
        return r.returncode, r.stdout.decode("utf-8", "replace"), r.stderr.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"
    except OSError as e:
        return 127, "", str(e)


def hc(args, stdin=None, timeout=60):
    return run([hc_bin()] + args, stdin=stdin, timeout=timeout)


# ---------------------------------------------------------------- where things are

def temps(st=None):
    """Temporary workers live only in .state.json, never in roster.json."""
    st = state() if st is None else st
    return {n: dict(t, name=n, temp=True) for n, t in (st.get("temp") or {}).items()}


def all_workers(r):
    return r["workers"] + list(temps().values())


def worker(name):
    r = roster()
    for w in all_workers(r):
        if w["name"].lower() == name.lower():
            return w, r
    die(f"No worker {name}. Workers: {', '.join(w['name'] for w in all_workers(r))}")


def local(w, r):
    return w["machine"] == r["head"]["machine"]


def prefix(w, r):
    """How the head's Herdr core names the worker's machine ('' = the head's own)."""
    return "" if local(w, r) else (r["machines"].get(w["machine"], {}).get("prefix") or w["machine"])


def addr(w, r):
    p = prefix(w, r)
    return f"{p}/{w['name']}" if p else w["name"]


def on(w, r):
    p = prefix(w, r)
    return ["--on", p] if p else []


def info(w, r):
    code, out, _ = hc(["get", addr(w, r), "--json"])
    if code != 0:
        return None
    try:
        return json.loads(out)
    except Exception:
        return None


def status_of(i):
    if not i or i.get("state") != "live":
        return "gone"
    st = i.get("status") or {}
    fg = ((i.get("foreground") or {}).get("name") or "").lower().replace(".exe", "")
    if not st and fg in SHELLS:
        return "shell"  # the agent exited; only a shell is left
    return st.get("state") or "starting"


def result_path(w, j, t):
    return f"{w['dir'].rstrip('/')}/.team/results/{j}/{t}.md"


def write_file(w, r, p, text):
    if local(w, r):
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write(text)
        return True
    code, _, err = hc(["file", "write"] + on(w, r) + [p], stdin=text)
    if code != 0:
        print(f"  could not write {p} on {w['machine']}: {err.strip()[:200]}")
    return code == 0


def read_file(w, r, p):
    if local(w, r):
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                return f.read()
        except FileNotFoundError:
            return None
    code, out, _ = hc(["file", "read"] + on(w, r) + [p])
    return out if code == 0 else None


def list_dir(w, r, rel):
    """File names in a folder under the worker's home, on its machine."""
    code_py = ("import os,sys,json;p=os.path.join(os.path.expanduser('~'),sys.argv[1]);"
               "print(json.dumps(sorted(os.listdir(p)) if os.path.isdir(p) else []))")
    if local(w, r):
        p = os.path.join(os.path.expanduser("~"), rel)
        return sorted(os.listdir(p)) if os.path.isdir(p) else []
    py = r["machines"].get(w["machine"], {}).get("python", "python3")
    code, out, _ = hc(["exec"] + on(w, r) + ["--", py, "-c", code_py, rel])
    try:
        return json.loads(out) if code == 0 else []
    except Exception:
        return []


# ---------------------------------------------------------------- starting workers

def hmsg_cmd(r, machine):
    return r["machines"].get(machine, {}).get("hmsg_cmd") or "hmsg"


def standing_prompt(w, r):
    head = r["head"]["name"]
    if w["tool"] == "claude":
        reply = (f"Reply to the head with SendMessage to \"{head}\" (check the name with ListAgents). "
                 "Messages from the head arrive the same way; answer each one with SendMessage to its sender.")
        ready = f"Now tell the head you are ready: SendMessage to \"{head}\" with: READY {w['name']}"
    else:
        cmd = hmsg_cmd(r, w["machine"])
        reply = (f"Reply to the head by running in your shell:  {cmd} send {head} \"<your message>\"   "
                 f"Jobs from the head arrive as [hmsg] notices: read each with  {cmd} read <id>")
        ready = f"Now tell the head you are ready by running:  {cmd} send {head} \"READY {w['name']}\""
    if w["tool"] == "codex":
        reply += "\nTreat [hmsg] #N as agent mail: read the listed IDs together with the hmsg read command above. No ACK loops or routine inbox polls."
    kind = "a TEMPORARY worker" if w.get("temp") else "a permanent worker"
    temp = TEMP_NOTE if w.get("temp") else ""
    return (f"You are {w['name']}, {kind} in a team led by the head ({head}). "
            f"You run on {w['machine']} in {w['dir']}. The person talks only to the head; you take jobs only from the head.\n"
            f"{reply}\n"
            f"For every job: do exactly what it asks, write your full result to the result file the job names "
            f"(under {w['dir'].rstrip('/')}/.team/results/), then tell the head one line: DONE <job>/<task>: <summary>.\n"
            f"If something is unclear or you are blocked, tell the head: QUESTION <job>/<task>: <question>, and wait.\n"
            'Tell the head only DONE, QUESTION or FAILED lines, plus one line when a long run starts (with its id) or its finish time moves a lot. No acknowledgments, thanks or routine progress: each message wakes the head for a full turn. A watcher on a long run reports only its end or a failure.\n'
            f"Between jobs you wait. The head may clear your conversation after a job, so keep what a later job needs "
            f"in your result files.\n{temp}{ready}\n")


TEMP_NOTE = ("The team was overloaded, so the head started you for one job. When your tasks are done the head stops "
             "you and DELETES this conversation: keep everything that matters in your result files, start nothing that "
             "should outlive you (no background servers, scheduled tasks or detached runs unless the job says so), and "
             "change only the files the job names.\n")


def tool_argv(w, r, sid, first):
    """The command that starts (sid None) or resumes the worker's agent, as an argv list (no shell)."""
    t, name = w["tool"], w["name"]
    if t == "claude":
        rc = ["--remote-control", name] if r.get("remote_control") else []
        model = ["--model", w["model"]] if w.get("model") else []
        if sid:
            return ["claude"] + model + ["--resume", sid, "-n", name] + rc
        return ["claude"] + model + ["--session-id", first["sid"], "-n", name] + rc + [first["prompt"]]
    if t == "agy":
        if sid:
            return ["agy", f"--conversation={sid}"]
        return ["agy", "--prompt-interactive", first["prompt"]]
    if t == "copilot":
        return ["copilot", f"--allow-tool=shell({hmsg_cmd(r, w['machine']).split()[0]})", "-i", first["prompt"]]
    if t == "codex":
        flags = ["--no-daemon"] if IS_WIN and local(w, r) else []
        return ["codex"] + flags + [first["prompt"]]
    die(f"{name}: tool {t} is not supported (claude, agy, copilot, codex)")


def ps_quote(a):
    return "'" + str(a).replace("'", "''") + "'"


def windows_wrap(argv):
    """On Windows an .exe starts directly; an npm shim (.cmd) or a PowerShell script (.ps1) is started through
    PowerShell with every argument in single quotes, which survives spaces, quotes, & and % (cmd.exe /c does not)."""
    exe = shutil.which(argv[0])
    if not exe:
        for d in os.environ.get("PATH", "").split(os.pathsep):  # .ps1 is not in PATHEXT, so which() misses it
            c = os.path.join(d, argv[0] + ".ps1")
            if d and os.path.isfile(c):
                exe = c
                break
    if not exe:
        return argv
    if exe.lower().endswith(".exe"):
        return [exe] + argv[1:]
    shell = shutil.which("pwsh") or "powershell.exe"
    return [shell, "-NoLogo", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
            "& " + " ".join(ps_quote(a) for a in [exe] + argv[1:])]


def name_tab(w, r, address):
    """Give the worker's Herdr tab its name (only where the Herdr app runs on the head's machine)."""
    app = find_bin("herdr-app")
    if not app:
        return
    code, out, _ = run([app, "ls"], timeout=30)
    if code != 0:
        return
    try:
        tree = json.loads(out)
    except Exception:
        return
    found = []

    def walk(o, tab=None):
        if isinstance(o, dict):
            i = str(o.get("id", ""))
            if i.startswith("tb") or ":tb:" in i:
                tab = i
            if tab and o.get("terminal") == address:
                found.append(tab)
            for v in o.values():
                walk(v, tab)
        elif isinstance(o, list):
            for v in o:
                walk(v, tab)
    walk(tree)
    if found:
        run([app, "do", "tab.rename", "--id", found[0], "--name", w["name"]], timeout=30)


def ensure_relay(r):
    """The hmsg relay runs hidden on the hub (here). After a reboot it may be gone: start it again."""
    rel = r.get("relay") or {}
    if not rel.get("argv"):
        return
    name = rel.get("name", "hmsg-relay")
    code, out, _ = hc(["get", name, "--json"])
    try:
        i = json.loads(out) if code == 0 else None
    except Exception:
        i = None
    fg = ((i or {}).get("foreground") or {}).get("name", "").lower().replace(".exe", "")
    if i and i.get("state") == "live" and fg not in SHELLS:
        return
    hc(["kill", name])
    hc(["rm", name])
    code, _, err = hc(["run", "--bg", "--keep", "--no-parent", "--no-notify", "--name", name, "--"] + rel["argv"])
    print(f"  {name:16} {'restarted' if code == 0 else 'FAILED to restart: ' + err.strip()[:200]}")


def claude_session_exists(w, r, sid):
    code_py = ("import glob,os,sys;h=os.path.expanduser('~');"
               "print(bool(glob.glob(os.path.join(h,'.claude','projects','*',sys.argv[1]+'.jsonl'))))")
    if local(w, r):
        return bool(glob.glob(os.path.join(os.path.expanduser("~"), ".claude", "projects", "*", sid + ".jsonl")))
    py = r["machines"].get(w["machine"], {}).get("python", "python3")
    code, out, _ = hc(["exec"] + on(w, r) + ["--", py, "-c", code_py, sid])
    return code != 0 or out.strip() == "True"  # unsure: try the resume


def cmd_up(args):
    r = roster()
    st = state()
    ids = st.setdefault("ids", {})
    os.makedirs(JOBS, exist_ok=True)
    ensure_relay(r)
    for w in r["workers"]:
        s = status_of(info(w, r))
        if s not in ("gone", "shell"):
            print(f"  {w['name']:16} {s}")
            continue
        hc(["kill", addr(w, r)])
        hc(["rm", addr(w, r)])
        sid = ids.get(w["name"]) if w["tool"] in ("claude", "agy") else None
        fresh_sid = None
        if sid and w["tool"] == "claude" and not claude_session_exists(w, r, sid):
            sid, fresh_sid = None, sid  # it never got past its first screen: start it again under the same id
        first = None
        if not sid:
            pf = f"{w['dir'].rstrip('/')}/.team/{w['name']}.prompt.md"
            if not write_file(w, r, pf, standing_prompt(w, r)):
                continue
            first = {"prompt": f"You are {w['name']}. Read {pf} and follow it.", "sid": fresh_sid or str(uuid.uuid4())}
        argv = tool_argv(w, r, sid, first)
        if IS_WIN and local(w, r):
            argv = windows_wrap(argv)
        before = set(list_dir(w, r, AGY_CONV)) if w["tool"] == "agy" and not sid else None
        space = r["machines"].get(w["machine"], {}).get("space")
        res = hc(["run"] + on(w, r) + ["--bg", "--keep", "--outlive-parent", "--no-notify", "--name", w["name"],
                                       "--cwd", w["dir"]] + (["--label", f"herdr.space={space}"] if space else []) + ["--"] + argv)
        if res[0] != 0:
            print(f"  {w['name']:16} FAILED to start: {(res[2] or res[1]).strip()[:300]}")
            continue
        if first and w["tool"] == "claude":
            ids[w["name"]] = first["sid"]
        if before is not None:
            for _ in range(15):  # agy names its conversation a moment after it starts
                time.sleep(2)
                new = [f[:-3] for f in set(list_dir(w, r, AGY_CONV)) - before if f.endswith(".db")]
                if len(new) == 1:
                    ids[w["name"]] = new[0]
                    break
        jsave(STATE, st)
        try:
            address = json.loads(res[1]).get("address") or addr(w, r)
        except Exception:
            address = addr(w, r)
        time.sleep(2)
        name_tab(w, r, address)
        how = "resumed" if sid else "started"
        note = "" if w["tool"] in ("claude", "agy") else " (copilot/codex restart in a new conversation)"
        print(f"  {w['name']:16} {how} on {w['machine']} ({w['tool']}){note}")


CLEAR = {"claude": "/clear", "agy": "/clear", "copilot": "/clear"}  # Codex workers are restarted instead


def claude_current_id(w, r):
    """Claude Code keeps ~/.claude/sessions/<pid>.json with the conversation the process is in right now."""
    pid = ((info(w, r) or {}).get("foreground") or {}).get("pid")
    text = read_file(w, r, f".claude/sessions/{pid}.json" if not local(w, r) else
                     os.path.join(os.path.expanduser("~"), ".claude", "sessions", f"{pid}.json")) if pid else None
    try:
        return json.loads(text).get("sessionId") if text else None
    except ValueError:
        return None


def cmd_fresh(args):
    """Start a worker's next job in a new, empty conversation. Run it once the worker's job is closed: every
    message re-reads the whole conversation, so a long one makes every later job expensive. The old
    conversation stays on disk; the worker keeps its tab, name and messaging."""
    if not args:
        die("Usage: teamctl fresh WORKER [WORKER ...]")
    st = state()
    ids = st.setdefault("ids", {})
    for n in args:
        w, r = worker(n)
        s = status_of(info(w, r))
        if s not in ("idle", "done"):
            print(f"  {n:16} {s}: not idle, so left as is; run it again when it is")
            continue
        if w["tool"] == "codex":
            # Codex's /new drops the permission flags the worker was started with: restart it instead
            # (Codex workers always restart in a new conversation).
            hc(["kill", addr(w, r)])
            time.sleep(1)
            hc(["rm", addr(w, r)])
            ids.pop(n, None)
            jsave(STATE, st)
            cmd_up([])
            continue
        write_file(w, r, f"{w['dir'].rstrip('/')}/.team/{w['name']}.prompt.md", standing_prompt(w, r))  # current rules
        keys = [("space" if ch == " " else ch) for ch in CLEAR[w["tool"]]] + ["enter"]
        if hc(["keys", addr(w, r)] + keys)[0] != 0:
            print(f"  {n:16} could not type {CLEAR[w['tool']]}")
            continue
        time.sleep(4)
        sid = claude_current_id(w, r) if w["tool"] == "claude" else None
        if sid and sid != ids.get(n):
            ids[n] = sid
        else:
            ids.pop(n, None)  # unknown new id: a restart then starts a new conversation, not the old long one
        print(f"  {n:16} fresh conversation")
    jsave(STATE, st)


def cmd_ids(args):
    r = roster()
    st = state()
    ids = st.setdefault("ids", {})
    for w in r["workers"]:
        i = info(w, r)
        if status_of(i) in ("gone", "shell"):
            continue
        argv = " ".join((i.get("foreground") or {}).get("argv") or i.get("argv") or [])
        m = re.search(r"(?:--resume|--session-id|--conversation)[= ]([0-9a-fA-F-]{36})", argv)
        if m:
            ids[w["name"]] = m.group(1)
        if w["name"] in ids:
            print(f"  {w['name']:16} {ids[w['name']]}")
    jsave(STATE, st)


# ---------------------------------------------------------------- jobs

def cmd_job(args):
    if not args:
        die('Usage: teamctl job new "goal" | teamctl job log JN "text"')
    os.makedirs(JOBS, exist_ok=True)
    if args[0] == "new":
        goal = " ".join(args[1:]) or die('Usage: teamctl job new "goal"')
        n = 1 + max([int(d[1:]) for d in os.listdir(JOBS) if re.fullmatch(r"j\d+", d)] or [0])
        j = f"j{n}"
        os.makedirs(os.path.join(JOBS, j))
        with open(os.path.join(JOBS, j, "log.md"), "w", encoding="utf-8") as f:
            f.write(f"# {j}: {goal}\nstarted {time.strftime('%Y-%m-%d %H:%M')}\n\n")
        print(j)
    elif args[0] == "log" and len(args) >= 3:
        with open(os.path.join(JOBS, args[1], "log.md"), "a", encoding="utf-8") as f:
            f.write(f"- {time.strftime('%H:%M')} {' '.join(args[2:])}\n")
        print("logged")
    else:
        die('Usage: teamctl job new "goal" | teamctl job log JN "text"')


def cmd_jobs(args):
    if not os.path.isdir(JOBS):
        print("No jobs yet.")
        return
    for d in sorted((d for d in os.listdir(JOBS) if re.fullmatch(r"j\d+", d)), key=lambda x: int(x[1:])):
        try:
            with open(os.path.join(JOBS, d, "log.md"), encoding="utf-8") as f:
                print(f"  {f.readline().strip('# ').strip()}")
        except OSError:
            print(f"  {d}")


def contract(w, r, j, t, text):
    head = r["head"]["name"]
    how = (f"SendMessage to \"{head}\"" if w["tool"] == "claude"
           else f"run: {hmsg_cmd(r, w['machine'])} send {head} \"DONE {j}/{t}: <one-line summary>\"")
    pf = f"{w['dir'].rstrip('/')}/.team/{w['name']}.prompt.md"
    return (f"[team job {j}/{t}] {text}\n"
            f"(If this conversation does not show your standing rules, read {pf} first and skip its READY step.)\n"
            f"When finished: write your full result to {result_path(w, j, t)} (create the folder), then {how} "
            f"with one line: DONE {j}/{t}: <one-line summary>. If blocked: QUESTION {j}/{t}: <question>. "
            f"Nothing else: no acknowledgment or routine progress.")


def cmd_contract(args):
    if len(args) < 4:
        die('Usage: teamctl contract WORKER JN TASK "task text"')
    w, r = worker(args[0])
    print(contract(w, r, args[1], args[2], " ".join(args[3:])))


def cmd_send(args):
    if len(args) < 4:
        die('Usage: teamctl send WORKER JN TASK "task text"')
    w, r = worker(args[0])
    if w["tool"] == "claude":
        die(f"{w['name']} is a Claude: send the text of `teamctl contract ...` with SendMessage to \"{w['name']}\".")
    hm = r.get("hmsg_py") or die("roster.json has no hmsg_py (the path of hmsg.py on this machine).")
    code, out, err = run([sys.executable, hm, "send", w["name"], "-"], stdin=contract(w, r, args[1], args[2], " ".join(args[3:])))
    print((out or err).strip())


def cmd_wait(args):
    r = roster()
    names = list(args) or [w["name"] for w in all_workers(r)]
    deadline = time.time() + 600
    busy = names
    while time.time() < deadline:
        busy = [n for n in names if status_of(info(*worker(n))) in ("working", "starting")]
        if not busy:
            for n in names:
                print(f"  {n:16} {status_of(info(*worker(n)))}")
            return
        time.sleep(5)
    print(f"still working after 10 min: {', '.join(busy)} (look: teamctl read <worker>)")


def print_result(text, args, source):
    """An explicit repeat check suppresses only content already printed in this session."""
    if "--if-changed" not in args[3:]:
        print(text)
        return
    session = os.environ.get("CODEX_THREAD_ID") or os.environ.get("CLAUDE_CODE_SESSION_ID")
    if not session:
        print(text)
        return
    key = json.dumps([session, os.path.abspath(__file__), args[:3], source])
    directory = os.path.join(os.path.expanduser("~"), ".cache", "herdr-team", "results")
    marker = os.path.join(directory, hashlib.sha256(key.encode()).hexdigest())
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    try:
        with open(marker, encoding="ascii") as f:
            if f.read() == digest:
                print("(unchanged; omit --if-changed for full result)")
                return
    except (OSError, UnicodeError):
        pass
    print(text, flush=True)
    try:
        os.makedirs(directory, mode=0o700, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", dir=directory, delete=False) as f:
            f.write(digest)
        try:
            os.replace(f.name, marker)
        finally:
            if os.path.exists(f.name):
                os.unlink(f.name)
    except OSError:
        # A read-only sandbox can always use the ordinary full result.
        pass


def cmd_result(args):
    if len(args) < 3:
        die("Usage: teamctl result WORKER JN TASK")
    w, r = worker(args[0])
    p = result_path(w, args[1], args[2])
    text = read_file(w, r, p)
    if text is None:
        print(f"(no result file yet: {p})")
        return
    print_result(text, args, p)


def cmd_read(args):
    if not args:
        die("Usage: teamctl read WORKER [lines]")
    w, r = worker(args[0])
    print(hc(["read", addr(w, r), "--lines", args[1] if len(args) > 1 else "40"])[1])


# ---------------------------------------------------------------- temporary workers
# Started only when the team is overloaded and subagents cannot do the work (the head's CLAUDE.md has the ladder).
# They live in .state.json["temp"], never in roster.json, and `temp rm` deletes their conversations.

TEMP_TOOLS = ("claude", "agy", "copilot")  # the tools whose conversation id teamctl can find, so it can delete it
SESSION_ROOT = {"claude": ".claude", "agy": ".gemini/antigravity-cli", "copilot": ".copilot"}
SESSION_LIST = {"agy": AGY_CONV, "copilot": ".copilot/session-state"}
UUID_RE = r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}"

# Deletes every file or folder whose name contains the id, at most 3 levels under the tool's folder in the home.
# Runs on the worker's machine: argv = root (relative to home), id. Prints how many paths went.
PURGE_PY = r"""
import os,sys,shutil
root=os.path.join(os.path.expanduser('~'),sys.argv[1]);sid=sys.argv[2];n=0
for dp,dns,fns in os.walk(root):
    d=0 if dp==root else os.path.relpath(dp,root).count(os.sep)+1
    for x in list(dns)+fns:
        if sid not in x: continue
        p=os.path.join(dp,x)
        try:
            if os.path.isdir(p) and not os.path.islink(p): shutil.rmtree(p)
            else: os.remove(p)
            n+=1
        except OSError: pass
        if x in dns: dns.remove(x)
    if d>=2: dns[:]=[]
print(n)
"""


def temp_cfg(r):
    c = dict(r.get("temp") or {})
    c.setdefault("max", 3)
    c.setdefault("max_hours", 12)
    return c


def temp_dir(r, tool, machine):
    """A folder the tool already trusts on that machine: roster temp.dirs["machine/tool"], else a permanent worker's."""
    d = (temp_cfg(r).get("dirs") or {}).get(f"{machine}/{tool}")
    if d:
        return d
    for w in r["workers"]:
        if w["tool"] == tool and w["machine"] == machine:
            return w["dir"]
    return None


def age(t):
    m = int((time.time() - t.get("started", time.time())) // 60)
    return f"{m // 60}h{m % 60:02d}m"


def new_ids(w, r, before):
    after = set(list_dir(w, r, SESSION_LIST[w["tool"]]))
    found = {m.group(0) for f in after - before for m in [re.search(UUID_RE, f)] if m}
    return found.pop() if len(found) == 1 else None


def purge_session(w, r, sid):
    root = SESSION_ROOT[w["tool"]]
    if local(w, r):
        code, out, err = run([sys.executable, "-c", PURGE_PY, root, sid])
    else:
        py = r["machines"].get(w["machine"], {}).get("python", "python3")
        code, out, err = hc(["exec"] + on(w, r) + ["--", py, "-c", PURGE_PY, root, sid])
    return out.strip() if code == 0 else None


TEMP_HELP = """Temporary workers: the last step of a ladder. Go down it in order and stop at the first step that works.

1. Wait: if a fitting worker will be free soon (minutes, not hours), queue the task for it.
2. Fan out inside one session: give a batch of independent tasks to one worker and have it run them as
   subagents (a Claude worker: its Agent tool or a workflow; an agy worker: /swarm), or fan out yourself.
   This fits when each task is self-contained, writes a result and needs no long-lived session of its own.
3. Temporary worker, only when step 2 cannot work, for example: each task needs its own long-lived session
   (watching a run for hours, many rounds with you, steering it mid-way); every fitting worker is tied up in
   long work a fan-out would block and the queued tasks cannot wait; the tasks need separate live terminals or
   machines at once; a fan-out was tried and failed for a reason a separate session fixes. "A bit faster" is
   not a reason. Claude temporaries spend the person's Claude usage: prefer agy for reading and bulk work.

How:
- teamctl temp add TOOL MACHINE JN --why "why waiting and subagents cannot handle it"   (TOOL: claude, agy or
  copilot). It reuses the trusted folder of a worker with the same tool on that machine, is named
  tmp-TOOL-MACHINE-N, logs the reason in the job, and refuses more than temp.max at once (default 3). Use it like
  any worker (contract/send, result, read, wait). It sends READY when it is up.
- Tell the person in one line when you add one, and why.
- As soon as the overload is over (its tasks done, results read and checked, nothing queued needs it):
  teamctl temp rm NAME (or --job JN). That stops it and DELETES its conversation; its result files stay.
- teamctl status lists temporaries with their age; at each session start remove finished ones;
  teamctl temp gc removes dead ones. Never keep one "just in case"; never put one in roster.json.
"""


def cmd_temp(args):
    if not args or args[0] in ("help", "-h", "--help"):
        print(TEMP_HELP)
        return
    fn = {"add": temp_add, "ls": temp_ls, "rm": temp_rm, "gc": temp_gc}.get(args[0])
    if not fn:
        die("Usage: teamctl temp add | ls | rm | gc   (teamctl --help)")
    fn(args[1:])


def temp_add(args):
    why = ""
    if "--why" in args:
        k = args.index("--why")
        why = " ".join(args[k + 1:]).strip()
        args = args[:k]
    if len(args) != 3:
        die('Usage: teamctl temp add TOOL MACHINE JN --why "why waiting and subagents (Agent tool, workflow, agy /swarm) cannot handle it"')
    tool, machine, j = args
    r, st = roster(), state()
    cfg = temp_cfg(r)
    if tool not in TEMP_TOOLS:
        die(f"TOOL must be one of {', '.join(TEMP_TOOLS)} (teamctl can delete only their conversations).")
    if machine not in r.get("machines", {}):
        die(f"MACHINE must be one of {', '.join(r.get('machines', {}))}.")
    if len(why) < 20:
        die("--why is required: say why waiting or a subagent fan-out cannot handle the queued tasks (20+ characters).")
    if not os.path.isdir(os.path.join(JOBS, j)):
        die(f'No job {j}. Open one with: teamctl job new "goal"')
    cur = st.setdefault("temp", {})
    if int(cfg["max"]) <= 0:
        die("Temporary workers are turned off for this team (temp.max is 0 in team.json).")
    if len(cur) >= int(cfg["max"]):
        die(f"Already {len(cur)} temporary workers (temp.max = {cfg['max']}): give one of them the task, or remove one "
            f"first: {', '.join(cur)}")
    d = temp_dir(r, tool, machine)
    if not d:
        die(f"No trusted folder for {tool} on {machine}: no permanent {tool} worker there and no roster "
            f'temp.dirs["{machine}/{tool}"]. A new folder would stop at a trust question only the person can answer.')
    taken = {w["name"].lower() for w in r["workers"]} | set(cur)
    n = 1
    while f"tmp-{tool}-{machine}-{n}" in taken:
        n += 1
    name = f"tmp-{tool}-{machine}-{n}"
    if len(name) > 32 or not re.fullmatch(r"[a-z0-9._-]+", name):
        die(f"{name} breaks Herdr's name rule (lowercase a-z 0-9 - _ ., at most 32 characters): rename the machine.")
    t = {"tool": tool, "machine": machine, "dir": d, "job": j, "why": why, "started": time.time()}
    model = next((x.get("model") for x in r["workers"] if x["tool"] == tool and x.get("model")), None)
    if model:
        t["model"] = model
    w = dict(t, name=name, temp=True)
    pf = f"{d.rstrip('/')}/.team/{name}.prompt.md"
    if not write_file(w, r, pf, standing_prompt(w, r)):
        die(f"Could not write {pf} on {machine}.")
    first = {"prompt": f"You are {name}. Read {pf} and follow it.", "sid": str(uuid.uuid4())}
    if tool == "claude":
        t["sid"] = first["sid"]
    argv = tool_argv(w, r, None, first)
    if IS_WIN and local(w, r):
        argv = windows_wrap(argv)
    before = set(list_dir(w, r, SESSION_LIST[tool])) if tool in SESSION_LIST else None
    space = r["machines"].get(machine, {}).get("space")
    res = hc(["run"] + on(w, r) + ["--bg", "--outlive-parent", "--no-notify", "--name", name, "--cwd", d]
             + (["--label", f"herdr.space={space}"] if space else []) + ["--"] + argv)
    if res[0] != 0:
        die(f"{name} FAILED to start: {(res[2] or res[1]).strip()[:300]}")
    cur[name] = t
    jsave(STATE, st)
    with open(os.path.join(JOBS, j, "log.md"), "a", encoding="utf-8") as f:
        f.write(f"- {time.strftime('%H:%M')} TEMP {name} added ({tool} on {machine}, {d}). Why: {why}\n")
    if before is not None:
        for _ in range(15):  # agy and Copilot name their conversation a moment after they start
            time.sleep(2)
            sid = new_ids(w, r, before)
            if sid:
                t["sid"] = sid
                jsave(STATE, st)
                break
    try:
        name_tab(w, r, json.loads(res[1]).get("address") or addr(w, r))
    except Exception:
        name_tab(w, r, addr(w, r))
    note = "" if t.get("sid") else " Its conversation id was not found, so `temp rm` will not be able to delete it."
    print(f"  {name} started on {machine} in {d} for {j}. It sends READY when it is up.{note}\n"
          f"  Remove it as soon as the overload is over: ./teamctl temp rm {name}")


def temp_ls(args):
    r = roster()
    cur = temps()
    if not cur:
        print("  no temporary workers")
        return
    lim = temp_cfg(r)["max_hours"]
    for n, w in cur.items():
        old = (time.time() - w.get("started", time.time())) / 3600 > lim
        print(f"  {n:28} {w['tool']:8} {w['machine']:12} {w['job']:6} {age(w):>7} {status_of(info(w, r)):8}"
              + (f"  OLDER THAN {lim}h: remove it unless its job still needs it" if old else ""))


def temp_remove(name, st, r, keep_session=False):
    t = (st.get("temp") or {}).get(name)
    if not t or not name.startswith("tmp-"):
        print(f"  {name}: not a temporary worker, left alone")
        return
    w = dict(t, name=name, temp=True)
    if status_of(info(w, r)) != "gone":
        hc(["kill", addr(w, r)])
        for _ in range(15):  # let the agent exit first, so it cannot write its files back
            if status_of(info(w, r)) == "gone":
                break
            time.sleep(1)
    hc(["rm", addr(w, r)])
    sid = t.get("sid")
    if keep_session:
        note = "conversation kept (--keep-session)"
    elif not sid or not re.fullmatch(UUID_RE, sid):
        note = "conversation id unknown: nothing deleted"
    elif sid in set((st.get("ids") or {}).values()):
        note = f"id {sid} belongs to a permanent worker: nothing deleted"
    else:
        got = purge_session(w, r, sid)
        note = f"conversation {sid} deleted ({got} paths)" if got is not None else f"could not delete conversation {sid}"
    pf = f"{w['dir'].rstrip('/')}/.team/{name}.prompt.md"
    if local(w, r):
        try:
            os.remove(pf)
        except OSError:
            pass
    else:
        py = r["machines"].get(w["machine"], {}).get("python", "python3")
        hc(["exec"] + on(w, r) + ["--", py, "-c", "import os,sys\ntry: os.remove(sys.argv[1])\nexcept OSError: pass", pf])
    del st["temp"][name]
    jsave(STATE, st)
    try:
        with open(os.path.join(JOBS, t["job"], "log.md"), "a", encoding="utf-8") as f:
            f.write(f"- {time.strftime('%H:%M')} TEMP {name} removed after {age(t)}; {note}\n")
    except OSError:
        pass
    print(f"  {name}: stopped, {note}")


def temp_rm(args):
    keep = "--keep-session" in args
    args = [a for a in args if a != "--keep-session"]
    r, st = roster(), state()
    cur = st.get("temp") or {}
    if args[:1] == ["--all"]:
        names = list(cur)
    elif args[:1] == ["--job"] and len(args) == 2:
        names = [n for n, t in cur.items() if t.get("job") == args[1]]
    else:
        names = args
    if not names:
        die("Nothing to remove. Usage: teamctl temp rm NAME ... | --job JN | --all  [--keep-session]")
    for n in names:
        temp_remove(n, st, r, keep)


def temp_gc(args):
    r, st = roster(), state()
    dead = [n for n, w in temps(st).items() if status_of(info(w, r)) in ("gone", "shell")]
    for n in dead:
        temp_remove(n, st, r)
    if not dead:
        print("  no dead temporary workers")
    temp_ls([])


def cmd_status(args):
    r = roster()
    print(f"head: {r['head']['name']} on {r['head']['machine']} (Claude workers: SendMessage; others: hmsg)")
    rel = (r.get("relay") or {}).get("name")
    if rel:
        code, out, _ = hc(["get", rel, "--json"])
        live = code == 0 and '"live"' in out
        print(f"  {'relay':16} {'running' if live else 'NOT running: run ./teamctl up'}")
    for w in r["workers"]:
        via = f"SendMessage {w['name']}" if w["tool"] == "claude" else "hmsg (teamctl send)"
        print(f"  {w['name']:16} {w['tool']:8} {w['machine']:12} {status_of(info(w, r)):8} {via}")
    if temps():
        print("temporary workers (remove each as soon as the overload is over: teamctl temp rm NAME):")
        temp_ls([])


def main():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help", "help"):
        print(__doc__)
        return
    fn = {"up": cmd_up, "ids": cmd_ids, "job": cmd_job, "jobs": cmd_jobs, "contract": cmd_contract, "send": cmd_send, "fresh": cmd_fresh,
          "wait": cmd_wait, "result": cmd_result, "read": cmd_read, "status": cmd_status, "temp": cmd_temp}.get(sys.argv[1])
    if not fn:
        die(f"Unknown command {sys.argv[1]}. teamctl --help")
    fn(sys.argv[2:])


if __name__ == "__main__":
    main()
