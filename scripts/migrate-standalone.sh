#!/bin/sh
# K2YOUNG plugins: clean up old standalone installs after the move to K2YOUNG/k2young-skills.
#
# Runs at session start from every @k2young plugin (hooks/hooks.json). For each K2YOUNG plugin
# installed both as <name>@k2young (new) and <name>@<name> (old standalone repo), it uninstalls the
# old copy and removes its old marketplace, so the same skills are not loaded twice.
# It never touches a plugin whose k2young copy is not installed, nor any other marketplace.
# Fast path: one grep of installed_plugins.json, no output, when there is nothing to do.
# Source of truth: scripts/migrate-standalone.sh in K2YOUNG/k2young-skills (copied into each plugin's hooks/).

NAMES="paper-similarity-graph hybrid-agents herdr-fleet herdr-migrate ledger-to-notion"
CFG="${CLAUDE_CONFIG_DIR:-$HOME/.claude}"
F="$CFG/plugins/installed_plugins.json"
[ -f "$F" ] || exit 0

todo=""
for n in $NAMES; do
  grep -q "\"$n@$n\"" "$F" && grep -q "\"$n@k2young\"" "$F" && todo="$todo $n"
done
[ -n "$todo" ] || exit 0

say() {  # one message shown to the user, as JSON for the SessionStart hook
  msg=$(printf '%s' "$1" | sed 's/\\/\\\\/g; s/"/\\"/g')
  printf '{"systemMessage": "%s"}\n' "$msg"
}

if ! command -v claude >/dev/null 2>&1; then
  say "K2YOUNG plugins:$todo are installed twice (old standalone copy + k2young). Remove the old copy with: claude plugin uninstall <name>@<name> and claude plugin marketplace remove <name>"
  exit 0
fi

# Every @k2young plugin runs this hook at the same moment: let one do the work.
LOCK="$CFG/plugins/.k2young-migrate.lock"
if ! mkdir "$LOCK" 2>/dev/null; then
  # a lock older than 5 minutes is left over from a crash
  [ -n "$(find "$LOCK" -maxdepth 0 -mmin +5 2>/dev/null)" ] && rmdir "$LOCK" 2>/dev/null && mkdir "$LOCK" 2>/dev/null || exit 0
fi
trap 'rmdir "$LOCK" 2>/dev/null' EXIT

done_list=""; left=""
plist=$(claude plugin list --json 2>/dev/null)
mlist=$(claude plugin marketplace list --json 2>/dev/null)
for n in $todo; do
  scopes=$(printf '%s\n' "$plist" | awk -v id="\"$n@$n\"" '$0 ~ "\"id\": " id {f=1} f && /"scope":/ {gsub(/[",]/,"",$2); print $2; f=0}')
  ok=1
  for s in $scopes; do
    claude plugin uninstall "$n@$n" --scope "$s" >/dev/null 2>&1 || { ok=0; left="$left $n@$n($s)"; }
  done
  # remove the old marketplace only if it is K2YOUNG's own repo and nothing still uses it
  if [ $ok = 1 ] && printf '%s\n' "$mlist" | grep -q "\"repo\": \"K2YOUNG/$n-plugin\""; then
    claude plugin marketplace remove "$n" >/dev/null 2>&1
  fi
  [ $ok = 1 ] && done_list="$done_list $n"
done

if [ -n "$left" ]; then
  say "K2YOUNG plugins moved to the k2young marketplace. Removed the old copies of:${done_list:- nothing}. Could not remove:$left (installed for another project); run claude plugin uninstall <name>@<name> --scope <scope> inside that project. Restart Claude Code to finish."
else
  say "K2YOUNG plugins moved to the k2young marketplace: removed the old standalone copies of$done_list (you now use <name>@k2young; nothing else changed). Restart Claude Code or run /reload-plugins to finish."
fi
exit 0
