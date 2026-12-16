#!/usr/bin/env bash
#
# Infra script: offboard a client from the shared-collection/tenant model
# (the counterpart to infra/deprovision_client.sh, which is for the prefix
# model instead -- see infra/provision_tenant.sh for when to use which).
#
# Usage:
#   ./infra/deprovision_tenant.sh --collection Documents --client acme
#       -> revokes access (deletes user + role) but LEAVES the tenant's data intact
#
#   ./infra/deprovision_tenant.sh --collection Documents --client acme --delete-data
#       -> also deletes the tenant itself (and all its data), destructive, asks to confirm

set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
source ./common.sh

COLLECTION=""
CLIENT=""
DELETE_DATA="false"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --collection) COLLECTION="$2"; shift 2 ;;
    --client) CLIENT="$2"; shift 2 ;;
    --delete-data) DELETE_DATA="true"; shift ;;
    *) echo "Unknown argument: $1" >&2; exit 1 ;;
  esac
done

if [[ -z "${COLLECTION}" || -z "${CLIENT}" ]]; then
  echo "Usage: $0 --collection <Name> --client <name> [--delete-data]" >&2
  exit 1
fi

CLIENT_NAME="$(validate_existing_client_name "${CLIENT}")"
TENANT="${CLIENT_NAME}"  # matches provision_tenant.sh's 1:1 naming
ROLE="tenant_${COLLECTION}_${CLIENT_NAME}"
USER="$(user_id "${CLIENT_NAME}")"

if [[ "${DELETE_DATA}" == "true" ]]; then
  EXISTING_TENANTS=$(weaviate_api GET "schema/${COLLECTION}/tenants" | jq -r '.[].name' | strip_cr)
  if grep -qx "${TENANT}" <<<"${EXISTING_TENANTS}"; then
    echo "About to PERMANENTLY DELETE tenant '${TENANT}' (and all its data) from '${COLLECTION}'."
    read -r -p "Type the client name again to confirm deletion: " CONFIRM
    if [[ "${CONFIRM}" != "${CLIENT_NAME}" ]]; then
      echo "Confirmation did not match. Aborting data deletion."
    else
      # NOTE: confirmed live against the actual server (1.41.3) -- the body
      # is a bare JSON array of tenant name strings (matching POST's own
      # body shape), NOT {"tenants": [...]} as at least one third-party doc
      # claims. The server rejects that wrapped form with "cannot unmarshal
      # object into Go value of type []string".
      DELETE_BODY=$(jq -n --arg t "${TENANT}" '[$t]')
      weaviate_api DELETE "schema/${COLLECTION}/tenants" "${DELETE_BODY}" >/dev/null
      echo "Deleted tenant '${TENANT}' from '${COLLECTION}'"
    fi
  else
    echo "Tenant '${TENANT}' not found in '${COLLECTION}' (already removed?)"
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
  echo "Note: tenant '${TENANT}' was left in place in '${COLLECTION}'. Re-run with"
  echo "--delete-data to remove it, or re-provision the client later to regain"
  echo "access to the same data."
fi
