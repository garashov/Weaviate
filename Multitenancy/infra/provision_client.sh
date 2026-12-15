#!/usr/bin/env bash
#
# Infra script: onboard a new client/project with its own self-serve
# "namespace" (the Postgres-schema analogue). Pure curl + jq, no Python.
#
# The client is granted a collection-name PREFIX, e.g. "acme_*". From that
# point on they can create, read, update and delete as many collections as
# they like, as long as the name starts with their prefix -- with zero
# further infra involvement.
#
# Usage:
#   ./infra/provision_client.sh --client acme --access read-write
#   ./infra/provision_client.sh --client acme --access read-only
#
# Run once per client/project. Re-running is safe (idempotent): it reuses
# the existing role/user if they already exist, but will NOT print a new API
# key for an existing user (the key is shown only once, at creation time) --
# use infra/rotate_client_key.sh to rotate it instead.

set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
source ./common.sh

ACCESS="read-write"
CLIENT=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --client) CLIENT="$2"; shift 2 ;;
    --access) ACCESS="$2"; shift 2 ;;
    *) echo "Unknown argument: $1" >&2; exit 1 ;;
  esac
done

if [[ -z "${CLIENT}" ]]; then
  echo "Usage: $0 --client <name> [--access read-write|read-only]" >&2
  exit 1
fi
if [[ "${ACCESS}" != "read-write" && "${ACCESS}" != "read-only" ]]; then
  echo "--access must be 'read-write' or 'read-only'" >&2
  exit 1
fi

CLIENT_NAME="$(validate_client_name "${CLIENT}")"
PREFIX="$(collection_prefix "${CLIENT_NAME}")"
# RBAC permission JSON needs the CAPITALIZED form -- see common.sh for why.
PREFIX_RBAC="$(collection_prefix_capitalized "${CLIENT_NAME}")"
ROLE="$(role_name "${CLIENT_NAME}")"
USER="$(user_id "${CLIENT_NAME}")"

echo "Provisioning client '${CLIENT_NAME}'"
echo "  collection prefix : ${PREFIX}"
echo "  role              : ${ROLE}"
echo "  user              : ${USER}"
echo "  access level      : ${ACCESS}"

# --- 1. Create (or reuse) the role scoped to this client's prefix. ----------

if role_exists "${ROLE}" >/dev/null 2>&1; then
  echo "  -> role '${ROLE}' already exists, leaving permissions as-is"
else
  if [[ "${ACCESS}" == "read-only" ]]; then
    PERMISSIONS=$(jq -n --arg prefix "${PREFIX_RBAC}" '[
      {action: "read_collections", collections: {collection: $prefix}},
      {action: "read_data",        data:        {collection: $prefix, tenant: "*"}},
      {action: "read_tenants",     tenants:     {collection: $prefix, tenant: "*"}}
    ]')
  else
    PERMISSIONS=$(jq -n --arg prefix "${PREFIX_RBAC}" '[
      {action: "read_collections",   collections: {collection: $prefix}},
      {action: "create_collections", collections: {collection: $prefix}},
      {action: "update_collections", collections: {collection: $prefix}},
      {action: "delete_collections", collections: {collection: $prefix}},
      {action: "create_data", data: {collection: $prefix, tenant: "*"}},
      {action: "read_data",   data: {collection: $prefix, tenant: "*"}},
      {action: "update_data", data: {collection: $prefix, tenant: "*"}},
      {action: "delete_data", data: {collection: $prefix, tenant: "*"}},
      {action: "create_tenants", tenants: {collection: $prefix, tenant: "*"}},
      {action: "read_tenants",   tenants: {collection: $prefix, tenant: "*"}},
      {action: "update_tenants", tenants: {collection: $prefix, tenant: "*"}},
      {action: "delete_tenants", tenants: {collection: $prefix, tenant: "*"}}
    ]')
  fi

  ROLE_BODY=$(jq -n --arg name "${ROLE}" --argjson permissions "${PERMISSIONS}" \
    '{name: $name, permissions: $permissions}')
  weaviate_api POST "authz/roles" "${ROLE_BODY}" >/dev/null
  echo "  -> created role '${ROLE}' scoped to '${PREFIX}'"
fi

# --- 2. Create (or reuse) the dedicated user for this client. ---------------

API_KEY=""
if user_exists "${USER}" >/dev/null 2>&1; then
  echo "  -> user '${USER}' already exists -- NOT re-printing API key."
  echo "     If the key was lost, rotate it with:"
  echo "       ./infra/rotate_client_key.sh --client ${CLIENT_NAME}"
else
  CREATE_RESPONSE=$(weaviate_api POST "users/db/${USER}")
  # Response is the raw API key, either as a bare JSON string or under "apiKey"
  # depending on client-library version history -- handle both shapes.
  API_KEY=$(echo "${CREATE_RESPONSE}" | jq -r 'if type == "string" then . else (.apiKey // .apikey // empty) end' | strip_cr)
  if [[ -z "${API_KEY}" ]]; then
    echo "  -> created user '${USER}', but could not parse API key from response:" >&2
    echo "${CREATE_RESPONSE}" >&2
    exit 1
  fi
  echo "  -> created user '${USER}'"
fi

# --- 3. Assign the role to the user. ----------------------------------------

ASSIGN_BODY=$(jq -n --argjson roles "$(jq -n --arg r "${ROLE}" '[$r]')" '{roles: $roles}')
weaviate_api POST "authz/users/${USER}/assign" "${ASSIGN_BODY}" >/dev/null
echo "  -> assigned role '${ROLE}' to user '${USER}'"

echo
echo "Done."
if [[ -n "${API_KEY}" ]]; then
  echo "============================================================"
  echo "API KEY (shown once -- store in secrets manager now):"
  echo "  ${API_KEY}"
  echo "============================================================"
fi
echo
echo "Hand the client team:"
echo "  - Weaviate URL"
if [[ -n "${API_KEY}" ]]; then
  echo "  - the API key above"
else
  echo "  - their existing API key"
fi
echo "  - their collection prefix: '${CLIENT_NAME}_'"
echo "  - examples/client_usage_example.py as a starting template"
