#!/bin/sh
# k2young: tidy up older K2YOUNG installs once the single k2young plugin is installed.
#
# Runs at session start (hooks/hooks.json). It removes older copies of the same skills:
#   1. all@k2young and <name>@k2young from this marketplace (the 2.0 stubs, or 1.x per-skill
#      plugins), for <name> in paper-similarity-graph hybrid-agents herdr-fleet herdr-migrate
#      ledger-to-notion. Their skills now live in k2young, so keeping them loads skills twice.
#   2. old standalone installs <name>@<name> from the archived K2YOUNG/<name>-plugin repos, plus
#      their marketplace when it is K2YOUNG's own GitHub repo.
# It only acts on user-scope installs and on project/local installs of the project this session
# runs in; installs that belong to other projects are left for a session started there.
# Before removing an old copy in a scope it installs k2young@k2young in that same scope. That
# keeps the skills available wherever the old copy was, and marks k2young as installed by hand
# (otherwise it stays flagged as an auto-installed dependency of a stub, and a later
# `claude plugin prune` would remove it).
# It never touches any other plugin or marketplace.
# Fast path: a few greps of installed_plugins.json, no output, when there is nothing to do.

OLD="paper-similarity-graph hybrid-agents herdr-fleet herdr-migrate ledger-to-notion"
CFG="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
F="$CFG/plugins/installed_plugins.json"
[ -f "$F" ] || exit 0
grep -q '"k2young@k2young"' "$F" || exit 0

ids=""
for n in all $OLD; do grep -q "\"$n@k2young\"" "$F" && ids="$ids $n@k2young"; done   # "all" first: it depends on the others
for n in $OLD; do grep -q "\"$n@$n\"" "$F" && ids="$ids $n@$n"; done
[ -n "$ids" ] || exit 0
# Nothing could be done last time for this exact install list (old copies that belong to other
# projects): skip until installed_plugins.json changes.
SKIP="$CFG/plugins/.k2young-migrate.skip"
sum=$(cksum < "$F" 2>/dev/null)
[ -f "$SKIP" ] && [ "$(cat "$SKIP" 2>/dev/null)" = "$sum|$(pwd)" ] && exit 0

say() {  # one message shown to the user, as JSON for the SessionStart hook
  msg=$(printf '%s' "$1" | sed 's/\\/\\\\/g; s/"/\\"/g' | tr -d '\r\n')
  printf '{"systemMessage": "%s"}\n' "$msg"
}

if ! command -v claude >/dev/null 2>&1; then
  say "K2YOUNG skills now live in the k2young plugin, but older copies are still installed:$ids. Remove each with: claude plugin uninstall <id>"
  exit 0
fi

# Two sessions starting at once must not both do this.
LOCK="$CFG/plugins/.k2young-migrate.lock"
if ! mkdir "$LOCK" 2>/dev/null; then
  # a lock older than 5 minutes is left over from a crash
  [ -n "$(find "$LOCK" -maxdepth 0 -mmin +5 2>/dev/null)" ] && rmdir "$LOCK" 2>/dev/null && mkdir "$LOCK" 2>/dev/null || exit 0
fi
trap 'rmdir "$LOCK" 2>/dev/null' EXIT

PROJ="${CLAUDE_PROJECT_DIR:-$(pwd)}"
PROJ_REAL=$(cd "$PROJ" 2>/dev/null && pwd -P)
same_dir() {  # is $1 the project this session runs in?
  [ -n "$1" ] || return 1
  [ "$1" = "$PROJ" ] && return 0
  r=$(cd "$1" 2>/dev/null && pwd -P) && [ -n "$r" ] && [ "$r" = "$PROJ_REAL" ]
}

# One line per install: id|scope|projectPath|enabled  (claude plugin list --json prints flat objects)
entries=$(claude plugin list --json 2>/dev/null | awk '
  function val(s) { sub(/^[^:]*: */, "", s); sub(/,[ \t\r]*$/, "", s); gsub(/^"|"$/, "", s); gsub(/\\\\/, "\\", s); return s }
  /^  \{/ { id = ""; sc = ""; pp = ""; en = "true" }
  /^    "id":/          { id = val($0) }
  /^    "scope":/       { sc = val($0) }
  /^    "projectPath":/ { pp = val($0) }
  /^    "enabled":/     { en = val($0) }
  /^  \}/ { if (id != "") print id "|" sc "|" pp "|" en }')

removed=""; left=""; was_off=""; k2_in=""
mlist=""
for id in $ids; do
  for e in $(printf '%s\n' "$entries" | grep "^$id|" | tr ' ' '\001'); do
    e=$(printf '%s' "$e" | tr '\001' ' ')
    s=$(printf '%s' "$e" | cut -d'|' -f2); pp=$(printf '%s' "$e" | cut -d'|' -f3); en=$(printf '%s' "$e" | cut -d'|' -f4)
    case "$s" in
      user) dir="$PROJ" ;;
      project|local) same_dir "$pp" || continue; dir="$pp" ;;   # another project's install: leave it
      *) continue ;;
    esac
    # make sure k2young covers this scope (and is a manual install) before removing the old copy
    case " $k2_in " in *" $s "*) ;; *)
      (cd "$dir" && claude plugin install k2young@k2young --scope "$s" >/dev/null 2>&1) && k2_in="$k2_in $s" ;;
    esac
    case " $k2_in " in *" $s "*) ;; *) left="$left $id($s)"; continue ;; esac
    if (cd "$dir" && claude plugin uninstall "$id" --scope "$s" >/dev/null 2>&1); then
      removed="$removed $id"
      [ "$en" = "false" ] && was_off="$was_off ${id%@*}"
    else
      left="$left $id($s)"
    fi
  done
  # an old standalone marketplace goes once its plugin is gone, if it is K2YOUNG's own repo
  n=${id%@*}
  if [ "$id" = "$n@$n" ] && ! grep -q "\"$id\"" "$F"; then
    [ -n "$mlist" ] || mlist=$(claude plugin marketplace list --json 2>/dev/null)
    if printf '%s\n' "$mlist" | grep -q "\"repo\": \"K2YOUNG/$n-plugin\""; then
      claude plugin marketplace remove "$n" >/dev/null 2>&1
    elif printf '%s\n' "$mlist" | grep -q "\"name\": \"$n\""; then
      left="$left marketplace:$n(added from a folder or URL; remove with: claude plugin marketplace remove $n)"
    fi
  fi
done

if [ -z "$removed$left" ]; then printf '%s' "$sum|$(pwd)" > "$SKIP" 2>/dev/null; exit 0; fi
rm -f "$SKIP" 2>/dev/null
removed=$(printf '%s\n' $removed | sort -u | tr '\n' ' ' | sed 's/ $//')
msg="K2YOUNG skills now live in the k2young plugin (/k2young:<skill>)."
[ -n "$removed" ] && msg="$msg Removed the older copies: $removed."
[ -n "$was_off" ] && msg="$msg You had turned off:$was_off. Those skills are on again inside k2young; to keep one off, add a permissions deny rule such as Skill(k2young:<skill>)."
[ -n "$left" ] && msg="$msg Not removed:$left. Run claude plugin uninstall <id> --scope <scope> (inside the project it was installed for, if project or local)."
[ -n "$removed" ] && msg="$msg Restart Claude Code or run /reload-plugins to finish."
say "$msg"
exit 0
