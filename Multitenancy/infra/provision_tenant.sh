#!/usr/bin/env bash
#
# Infra script: the ALTERNATIVE onboarding path, for when multiple clients
# intentionally share one collection (same schema) and you want row-level
# (object-level) isolation instead of giving each client their own collection
# prefix.
#
# Use this only for collections you have deliberately designed to be shared
# and multi-tenant-enabled. For the default "give the client their own
# namespace" flow, use provision_client.sh instead.
#
# Prerequisite: the target collection must already exist with multi-tenancy
# enabled (see examples/shared_collection_schema.py -- this is a one-time
# schema decision, not something a client does themselves).
#
# Usage:
#   ./infra/provision_tenant.sh --collection Documents --client acme --access read-write

set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
source ./common.sh

COLLECTION=""
CLIENT=""
ACCESS="read-write"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --collection) COLLECTION="$2"; shift 2 ;;
    --client) CLIENT="$2"; shift 2 ;;
    --access) ACCESS="$2"; shift 2 ;;
    *) echo "Unknown argument: $1" >&2; exit 1 ;;
  esac
done

if [[ -z "${COLLECTION}" || -z "${CLIENT}" ]]; then
  echo "Usage: $0 --collection <Name> --client <name> [--access read-write|read-only]" >&2
  exit 1
fi

CLIENT_NAME="$(validate_client_name "${CLIENT}")"
TENANT="${CLIENT_NAME}"  # keep 1:1 with client id for simplicity/auditability
ROLE="tenant_${COLLECTION}_${CLIENT_NAME}"
USER="$(user_id "${CLIENT_NAME}")"

# --- 0. Verify the collection exists. ---------------------------------------

if ! weaviate_api_optional GET "schema/${COLLECTION}" >/dev/null; then
  echo "Collection '${COLLECTION}' does not exist. Create it first (with" >&2
  echo "multiTenancyConfig.enabled=true) -- this is a one-time infra/schema" >&2
  echo "step, not self-serve." >&2
  exit 1
fi

# --- 1. Create the tenant inside the collection, if it doesn't exist. ------

EXISTING_TENANTS=$(weaviate_api GET "schema/${COLLECTION}/tenants" | jq -r '.[].name' | strip_cr)
if grep -qx "${TENANT}" <<<"${EXISTING_TENANTS}"; then
  echo "Tenant '${TENANT}' already exists in '${COLLECTION}'"
else
  TENANT_BODY=$(jq -n --arg name "${TENANT}" '[{name: $name}]')
  weaviate_api POST "schema/${COLLECTION}/tenants" "${TENANT_BODY}" >/dev/null
  echo "Created tenant '${TENANT}' in collection '${COLLECTION}'"
fi

# --- 2. Create (or reuse) a role scoped to collection+tenant. --------------

if role_exists "${ROLE}" >/dev/null 2>&1; then
  echo "Role '${ROLE}' already exists, leaving permissions as-is"
else
  if [[ "${ACCESS}" == "read-only" ]]; then
    PERMISSIONS=$(jq -n --arg coll "${COLLECTION}" --arg tenant "${TENANT}" '[
      {action: "read_data", data: {collection: $coll, tenant: $tenant}}
    ]')
  else
    PERMISSIONS=$(jq -n --arg coll "${COLLECTION}" --arg tenant "${TENANT}" '[
      {action: "create_data", data: {collection: $coll, tenant: $tenant}},
      {action: "read_data",   data: {collection: $coll, tenant: $tenant}},
      {action: "update_data", data: {collection: $coll, tenant: $tenant}},
      {action: "delete_data", data: {collection: $coll, tenant: $tenant}}
    ]')
  fi
  ROLE_BODY=$(jq -n --arg name "${ROLE}" --argjson permissions "${PERMISSIONS}" \
    '{name: $name, permissions: $permissions}')
  weaviate_api POST "authz/roles" "${ROLE_BODY}" >/dev/null
  echo "Created role '${ROLE}' scoped to ${COLLECTION}/${TENANT}"
fi

# --- 3. Create (or reuse) the user and assign the role. --------------------

API_KEY=""
if user_exists "${USER}" >/dev/null 2>&1; then
  echo "User '${USER}' already exists -- not re-printing API key."
else
  CREATE_RESPONSE=$(weaviate_api POST "users/db/${USER}")
  API_KEY=$(echo "${CREATE_RESPONSE}" | jq -r 'if type == "string" then . else (.apiKey // .apikey // empty) end' | strip_cr)
  if [[ -z "${API_KEY}" ]]; then
    echo "Created user '${USER}', but could not parse API key from response:" >&2
    echo "${CREATE_RESPONSE}" >&2
    exit 1
  fi
  echo "Created user '${USER}'"
fi

ASSIGN_BODY=$(jq -n --argjson roles "$(jq -n --arg r "${ROLE}" '[$r]')" '{roles: $roles}')
weaviate_api POST "authz/users/${USER}/assign" "${ASSIGN_BODY}" >/dev/null
echo "Assigned role '${ROLE}' to user '${USER}'"

echo
echo "Done."
if [[ -n "${API_KEY}" ]]; then
  echo "============================================================"
  echo "API KEY (shown once):"
  echo "  ${API_KEY}"
  echo "============================================================"
fi
echo "Client must always pass tenant='${TENANT}' on every call to '${COLLECTION}'."
