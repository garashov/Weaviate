#!/usr/bin/env bash
#
# Infra script: offboard a client. Revokes access; optionally deletes their data.
#
# Usage:
#   ./infra/deprovision_client.sh --client acme
#       -> revokes access (deletes user + role) but LEAVES their collections intact
#
#   ./infra/deprovision_client.sh --client acme --delete-data
#       -> also deletes every collection matching the client's prefix (destructive, asks to confirm)

set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
source ./common.sh

CLIENT=""
DELETE_DATA="false"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --client) CLIENT="$2"; shift 2 ;;
    --delete-data) DELETE_DATA="true"; shift ;;
    *) echo "Unknown argument: $1" >&2; exit 1 ;;
  esac
done

if [[ -z "${CLIENT}" ]]; then
  echo "Usage: $0 --client <name> [--delete-data]" >&2
  exit 1
fi

CLIENT_NAME="$(validate_existing_client_name "${CLIENT}")"
# NOTE: Weaviate always capitalizes the first letter of stored collection
# names, so the literal prefix used for manual string matching below must
# match that capitalization, not the raw lowercase client name.
PREFIX_LITERAL="$(collection_name_prefix_literal "${CLIENT_NAME}")"
ROLE="$(role_name "${CLIENT_NAME}")"
USER="$(user_id "${CLIENT_NAME}")"

if [[ "${DELETE_DATA}" == "true" ]]; then
  # Legacy names could contain underscores, so another client's collections may
  # fall under this prefix (e.g. "acme" also matches "acme_eu"). Never delete
  # those: stop before changing anything.
  ALL_ROLE_NAMES="$(list_all_role_names)"
  OVERLAPPING=()
  while IFS= read -r name; do
    if [[ "${name}" == "${ROLE}_"* ]]; then
      OVERLAPPING+=("${name#client_}")
    fi
  done <<<"${ALL_ROLE_NAMES}"
  if [[ ${#OVERLAPPING[@]} -gt 0 ]]; then
    echo "Refusing --delete-data: prefix '${PREFIX_LITERAL}' also covers other client(s): ${OVERLAPPING[*]}" >&2
    echo "Nothing was changed. Run without --delete-data to revoke access only," >&2
    echo "or migrate/offboard those clients first." >&2
    exit 1
  fi

  mapfile -t ALL_COLLECTIONS < <(list_all_collection_names)
  TO_DELETE=()
  for name in "${ALL_COLLECTIONS[@]}"; do
    if [[ "${name}" == "${PREFIX_LITERAL}"* ]]; then
      TO_DELETE+=("${name}")
    fi
  done

  if [[ ${#TO_DELETE[@]} -gt 0 ]]; then
    echo "About to PERMANENTLY DELETE ${#TO_DELETE[@]} collection(s):"
    for name in "${TO_DELETE[@]}"; do
      echo "  - ${name}"
    done
    read -r -p "Type the client name again to confirm deletion: " CONFIRM
    if [[ "${CONFIRM}" != "${CLIENT_NAME}" ]]; then
      echo "Confirmation did not match. Aborting data deletion."
    else
      for name in "${TO_DELETE[@]}"; do
        weaviate_api DELETE "schema/${name}" >/dev/null
        echo "  deleted ${name}"
      done
    fi
  else
    echo "No collections found matching prefix '${PREFIX_LITERAL}'."
  fi
fi

if user_exists "${USER}" >/dev/null 2>&1; then
  weaviate_api DELETE "users/db/${USER}" >/dev/null
  echo "Deleted user '${USER}'"
else
  echo "User '${USER}' not found (already removed?)"
fi

if role_exists "${ROLE}" >/dev/null 2>&1; then
  weaviate_api DELETE "authz/roles/${ROLE}" >/dev/null
  echo "Deleted role '${ROLE}'"
else
  echo "Role '${ROLE}' not found (already removed?)"
fi

echo
echo "Done. Client access revoked."
if [[ "${DELETE_DATA}" != "true" ]]; then
  echo "Note: collections under '${PREFIX_LITERAL}' were left in place. Re-run with"
  echo "--delete-data to remove them, or re-provision the client later to regain"
  echo "access to the same data."
fi
