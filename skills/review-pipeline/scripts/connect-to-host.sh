#!/bin/bash
# Optional, for OpenBot users with more than one Mac. OpenBot only lets scripts on the computer that
# runs an agent reach it, so the reviewer agents live on one Mac (the "host" in your settings file)
# and every other Mac reaches them over SSH. Run this once on each Mac that isn't the host.
# Safe to run again. It asks for the host's login password once, to install this Mac's key there.
set -euo pipefail

here="$(cd "$(dirname "$0")/.." && pwd)"
settings="${REVIEW_PIPELINE_CONFIG:-$HOME/.config/second-opinion/review-pipeline.json}"
[ -f "$settings" ] || { echo "No settings file at $settings. See the README section 'OpenBot on more than one Mac'."; exit 1; }
read -r target computer < <(python3 -c 'import json,sys; h=json.load(open(sys.argv[1])).get("openbot",{}).get("host") or {}; print(h.get("ssh",""), h.get("computer",""))' "$settings")
[ -n "$target" ] && [ -n "$computer" ] || { echo "$settings has no openbot.host with \"ssh\" and \"computer\"."; exit 1; }
host="${target#*@}"

if [ "$(scutil --get LocalHostName)" = "$computer" ]; then
  echo "This Mac is the host ($computer). Nothing to set up here."; exit 0
fi

key="$HOME/.ssh/review_host_ed25519"
mkdir -p "$HOME/.ssh" && chmod 700 "$HOME/.ssh"
[ -f "$key" ] || ssh-keygen -q -t ed25519 -N "" -C "review-pipeline $(scutil --get LocalHostName)" -f "$key"

# Use that key for the host, and accept the host's identity the first time.
if ! grep -q "^Host $host\$" "$HOME/.ssh/config" 2>/dev/null; then
  printf '\nHost %s\n  IdentityFile %s\n  IdentitiesOnly yes\n  StrictHostKeyChecking accept-new\n' "$host" "$key" >> "$HOME/.ssh/config"
fi

if ssh -o BatchMode=yes -o ConnectTimeout=8 "$target" true 2>/dev/null; then
  echo "SSH to $computer already works."
else
  echo "Installing this Mac's key on $computer. Type $computer's login password when asked."
  ssh-copy-id -i "$key.pub" "$target"
fi

echo
python3 "$here/scripts/review.py" reviewers
