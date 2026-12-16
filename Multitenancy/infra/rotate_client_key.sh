#!/usr/bin/env bash
#
# Infra script: rotate a client's API key (invalidates the old one immediately).
# Use this if a client's key is lost/compromised, instead of re-running
# provision_client.sh (which won't print a key for an already-existing user).
#
# Works for both the prefix model (infra/provision_client.sh) and the tenant
# model (infra/provision_tenant.sh) -- both create a user named "svc_<client>".
#
# Usage:
#   ./infra/rotate_client_key.sh --client acme

set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
source ./common.sh

CLIENT=""
while [[ $# -gt 0 ]]; do
  case "$1" in
    --client) CLIENT="$2"; shift 2 ;;
    *) echo "Unknown argument: $1" >&2; exit 1 ;;
  esac
done

if [[ -z "${CLIENT}" ]]; then
  echo "Usage: $0 --client <name>" >&2
  exit 1
fi

CLIENT_NAME="$(validate_existing_client_name "${CLIENT}")"
USER="$(user_id "${CLIENT_NAME}")"

if ! user_exists "${USER}" >/dev/null 2>&1; then
  echo "User '${USER}' not found. Has this client been provisioned?" >&2
  exit 1
fi

echo "Rotating API key for user '${USER}' (client '${CLIENT_NAME}')"
echo "The OLD key will stop working immediately."
read -r -p "Type the client name again to confirm: " CONFIRM
if [[ "${CONFIRM}" != "${CLIENT_NAME}" ]]; then
  echo "Confirmation did not match. Aborting."
  exit 1
fi

RESPONSE=$(weaviate_api POST "users/db/${USER}/rotate-key")
NEW_KEY=$(echo "${RESPONSE}" | jq -r 'if type == "string" then . else (.apiKey // .apikey // empty) end' | strip_cr)

if [[ -z "${NEW_KEY}" ]]; then
  echo "Rotated, but could not parse new API key from response:" >&2
  echo "${RESPONSE}" >&2
  exit 1
fi

echo
echo "============================================================"
echo "NEW API KEY (shown once -- store in secrets manager now):"
echo "  ${NEW_KEY}"
echo "============================================================"
echo "Hand this to the client team; their old key no longer works."
