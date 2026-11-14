#!/bin/bash
# hc-restart.sh — restart ONE coding agent in an hc terminal and resume the same conversation.
#
# What it does, in order (and it stops at the first doubt):
#   1. refuses unless the agent is idle/done (never interrupts a working or blocked agent)
#   2. types /exit with `hc keys` (NOT `hc send`: send delivers a tagged peer message,
#      so the agent would just answer it instead of exiting)
#   3. waits for the agent's own exit line and takes the resume command from it
#      (the id in the launch argv can be stale; the exit line is authoritative)
#   4. removes the old terminal and starts a new one that runs the resume command
#
# usage: hc-restart.sh <addr> <machine|-> <name> <cwd> [fallback resume cmd...]
#   <addr>      current hc address of the agent (t7, box1/t1r) — see `hc ls`
#   <machine>   machine name from `hc machine ls`, or "-" for the local core
#   <name>      hc name for the new terminal
#   <cwd>       working directory for the new terminal (on that machine)
#   [fallback]  command to use if no resume id is printed (e.g. `claude --continue`)
#
# env (all optional):
#   PARENT=none|outlive   none (default): --no-parent, survives this terminal, but cannot
#                         `hc send` back to it.  outlive: --outlive-parent --no-notify, a
#                         child of this terminal that can report back to it.
#   SPACE=<id>            herdr-app space id, set as the label herdr.space=<id>
#   WHERE=<label>         display label, set as where=<label> (e.g. "box1 / reviewer")
#   PREFIX='...; '        put before the resume command (e.g. 'source ~/env.sh; ')
#   RSHELL=bash           shell used on a remote machine (default bash)
#   LSHELL=zsh|bash       shell used on the local core (default: basename of $SHELL)
#
# Exit codes: 2 not idle, 3 exit not confirmed, 4 no resume command, 5 start failed.
set -u
if [ $# -lt 4 ]; then sed -n '2,30p' "$0"; exit 1; fi
ADDR=$1 MACH=$2 NAME=$3 CWD=$4; shift 4
FALLBACK="$*"
PREFIX=${PREFIX:-}
PARENT=${PARENT:-none}
RSHELL=${RSHELL:-bash}
LSHELL=${LSHELL:-$(basename "${SHELL:-bash}")}

jget() { python3 -c "import sys,json
try: d=json.load(sys.stdin)
except Exception: sys.exit(0)
$1"; }

st=$(hc get "$ADDR" --json 2>/dev/null | jget "s=d.get('status') or {}; print(s.get('state') if isinstance(s,dict) else s)")
echo "[$NAME] before: $ADDR status=$st"
case "$st" in idle|done) ;; *) echo "[$NAME] SKIP: not idle/done ($st)"; exit 2;; esac

hc keys "$ADDR" / e x i t enter >/dev/null 2>&1
# exit lines printed by Claude Code, Codex, Copilot CLI and Antigravity (agy)
PAT="Resume this session with|Resume with -c|codex resume|Disconnected from this task|Resume +copilot|agy --conversation"
scr=""
for _ in 1 2 3 4 5 6 7 8 9 10; do
  sleep 2
  scr=$(hc read "$ADDR" --lines 30 2>/dev/null)
  echo "$scr" | tail -12 | grep -q -E "$PAT" && break
done
if ! echo "$scr" | tail -12 | grep -q -E "$PAT"; then
  echo "[$NAME] ABORT: exit not confirmed; the old terminal was left as it is"
  echo "$scr" | grep -v '^$' | tail -4
  exit 3
fi
CMD=$(echo "$scr" | grep -oE "(claude --resume [0-9a-f-]{36}|copilot --resume=[0-9a-f-]{36}|agy --conversation=[0-9a-f-]{36}|codex resume [0-9a-f-]{36})" | tail -1)
if [ -z "$CMD" ]; then CMD="$FALLBACK"; echo "[$NAME] no id on screen, using fallback: $CMD"
else echo "[$NAME] resume command from the exit screen: $CMD"; fi
[ -z "$CMD" ] && { echo "[$NAME] ABORT: no resume command (pass a fallback)"; exit 4; }

hc keep "$ADDR" --off >/dev/null 2>&1; hc kill "$ADDR" >/dev/null 2>&1; sleep 1; hc rm "$ADDR" >/dev/null 2>&1

args=(run --bg --name "$NAME" --cwd "$CWD" --keep)
if [ "$PARENT" = "outlive" ]; then args+=(--outlive-parent --no-notify); else args+=(--no-parent); fi
[ -n "${SPACE:-}" ] && args+=(--label "herdr.space=$SPACE")
[ -n "${WHERE:-}" ] && args+=(--label "where=$WHERE")
if [ "$MACH" = "-" ]; then
  out=$(hc "${args[@]}" -- "$LSHELL" -lic "$PREFIX$CMD; exec $LSHELL -li" 2>&1)
else
  out=$(hc "${args[@]}" --on "$MACH" -- "$RSHELL" -lic "$PREFIX$CMD; exec $RSHELL -li" 2>&1)
fi
ADDR2=$(echo "$out" | jget "print(d.get('address',''))")
if [ -z "$ADDR2" ]; then echo "[$NAME] START FAILED: ${out:0:300}"; exit 5; fi
echo "[$NAME] started as $ADDR2"
sleep 12
hc get "$ADDR2" --json 2>/dev/null | jget "print('[$NAME] record:', {k: d.get(k) for k in ('address','parent','keep')}, 'status:', d.get('status'))"
