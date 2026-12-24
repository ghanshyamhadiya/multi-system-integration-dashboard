#!/usr/bin/env bash
# Print only the verified deployment reference to stdout.
set -euo pipefail
repo=${1:?repository required}
tag=${2:?tag required}
ref="$repo:$tag"
log=$(mktemp)
trap 'rm -f -- "$log"' EXIT

docker tag integration-hub:local "$ref"
docker push "$ref" 2>&1 | tee "$log" >&2
# Local images can have several repository names. Use the manifest acknowledged
# by this push instead of assuming the first local RepoDigest belongs to it.
digest=$(awk -v tag="$tag:" '$1 == tag && $2 == "digest:" {print $3}' "$log")
if [[ ! "$digest" =~ ^sha256:[0-9a-f]{64}$ ]]; then
  echo "No unambiguous manifest digest returned for $ref" >&2
  exit 1
fi
docker pull "$repo@$digest" >&2
printf '%s@%s\n' "$repo" "$digest"
