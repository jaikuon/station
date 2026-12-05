#!/usr/bin/env bash
# Pair your Discord account with the keeper's bot. Keel.
#
# Who may talk to the keeper is a wall the keeper itself can't move, so the
# pairing happens here, from your terminal, not by asking the keeper. DM the
# bot first: it answers with a 6-character code. Then run, on the station:
#   sudo station-discord-pair <code>
# (the welcome's Discord step does this for you), or, on a station that
# doesn't have that command yet:
#   curl -fsSL https://raw.githubusercontent.com/jaikuon/station/main/install/discord-pair.sh | sudo bash -s <code>
#
# It adds your Discord account to the bot's allowlist, switches the bot to
# "allowlist only" (strangers get no answer and no codes), and drops the
# note that makes the bot reply "Paired!".
set -euo pipefail

CODE="${1:-}"
DIR=/var/lib/jarvis/.claude/channels/discord
ACCESS="$DIR/access.json"

die() {
  printf '\n\033[1;31mStopped:\033[0m %s\n' "$*"
  exit 1
}

[ "$(id -u)" = 0 ] || die "Run it with sudo."
[[ "$CODE" =~ ^[0-9a-f]{6}$ ]] || die "Give it the 6-character code the bot sent you, like 2fb615."
[ -f "$ACCESS" ] || die "No pairing is waiting: DM the bot first. It answers with a code."

now_ms=$(($(date +%s) * 1000))
sender=$(jq -r --arg c "$CODE" --argjson now "$now_ms" \
  '.pending[$c] // empty | select(.expiresAt > $now) | .senderId // empty' "$ACCESS")
[ -n "$sender" ] || die "That code isn't waiting any more (codes last an hour). DM the bot again for a new one, then run this with the new code."
chat=$(jq -r --arg c "$CODE" '.pending[$c].chatId // empty' "$ACCESS")

tmp=$(mktemp "$DIR/.access.XXXXXX")
jq --arg s "$sender" \
  '.allowFrom = (((.allowFrom // []) + [$s]) | unique) | .pending = {} | .dmPolicy = "allowlist"' \
  "$ACCESS" >"$tmp"
chown jarvis:jarvis "$tmp"
chmod 600 "$tmp"
mv -f "$tmp" "$ACCESS"

if [ -n "$chat" ]; then
  install -d -o jarvis -g jarvis -m 700 "$DIR/approved"
  printf '%s' "$chat" >"$DIR/approved/$sender"
  chown jarvis:jarvis "$DIR/approved/$sender"
  chmod 600 "$DIR/approved/$sender"
fi

printf '\n\033[1mPaired.\033[0m The bot says "Paired!" in a few seconds. From now on only your\naccount can message it, and what you send goes to the keeper.\n'
