#!/usr/bin/env bash
# One-time repair: get the station's first watch onto GitHub. Keel.
#
# For when the welcome's GitHub step says the courier couldn't deliver it.
# Run on the station, in a terminal:
#   curl -fsSL https://raw.githubusercontent.com/jaikuon/station/main/install/first-watch.sh | sudo bash
#
# What it does:
#   1. Brings in whatever reached GitHub's main after the install (as a merge,
#      so nothing on this laptop is lost) and pushes the result to main with
#      the courier's key, which is how the first watch goes up anyway.
#   2. Lets the courier read what it's handed (the inboxes' group).
#   3. Checks GitHub again, so `sudo station approve` shows the right change.
# It never deletes anything and never force-pushes.
set -euo pipefail

OWNER="${STATION_OWNER:-jaikuon}"
NAME="${STATION_REPO:-station}"
REPO=/var/lib/station/repo
KEY=/var/lib/courier/.ssh/id_ed25519
KNOWN=/etc/station/github_known_hosts
SW=/run/current-system/sw/bin

say() { printf '\n\033[1m%s\033[0m\n' "$*"; }
die() {
  printf '\n\033[1;31mStopped:\033[0m %s\n' "$*"
  exit 1
}
git_() { git -c safe.directory="$REPO" -C "$REPO" "$@" </dev/null; }

[ "$(id -u)" = 0 ] || die "Run it with sudo (see the command at the top of the checklist)."
[ -d "$REPO/.git" ] || die "This doesn't look like the station: there's no $REPO."
[ -f "$KEY" ] || die "The courier has no key yet. Run station welcome up to the GitHub step first."

say "1/3  Bringing in GitHub's main and sending the first watch"
git_ -c user.name="Station captain" -c user.email="captain@station.invalid" \
  pull --quiet --no-rebase --no-edit "https://github.com/${OWNER}/${NAME}.git" main ||
  die "Couldn't combine GitHub's main with this laptop's copy. Send Claude a photo of this screen."
GIT_SSH_COMMAND="ssh -i $KEY -o IdentitiesOnly=yes -o UserKnownHostsFile=$KNOWN -o StrictHostKeyChecking=yes -o BatchMode=yes" \
  git_ push --quiet "git@github.com:${OWNER}/${NAME}.git" HEAD:refs/heads/main ||
  die "GitHub refused the push. In the repo's Settings > Deploy keys, check 'station courier' is there with write access, then run this again."
echo "  GitHub's main is now $(git_ rev-parse --short HEAD), with this laptop's first watch in it."

say "2/3  Letting the courier read what it's handed"
for d in /var/lib/courier/inbox/captain /var/lib/courier/inbox/jarvis; do
  [ -d "$d" ] || continue
  chgrp courier "$d"
  chmod 2770 "$d"
  find "$d" -maxdepth 1 -type f -exec chgrp courier {} + -exec chmod g+r {} +
done
systemctl start --no-block courier.service || true
echo "  Done."

say "3/3  Checking GitHub again"
"$SW/station" apply </dev/null || true

cat <<'EOF'

Fixed. Next, in this terminal:
  1. sudo station approve    It lists what changed since your install (Claude's
                             fixes from install night). Type YES; it rebuilds
                             the station, which takes a few minutes.
  2. station welcome         It picks up the steps that were skipped.
EOF
