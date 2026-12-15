#!/usr/bin/env bash
#
# Infra audit script: list all multi-tenant collections and their tenants
# (the shared-collection/tenant model -- see infra/provision_tenant.sh),
# along with which role is scoped to each tenant.
#
# This is the tenant-model counterpart to infra/list_clients.sh, which audits
# the prefix/namespace model instead. Keep them separate: the two models have
# different shapes (client -> collections under a prefix, vs. collection ->
# tenants -> role), and merging them into one script would mean a confusing
# combined view or a --mode flag that's really two scripts wearing one filename.
#
# Usage:
#   ./infra/list_tenants.sh

set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
source ./common.sh

SCHEMA_JSON=$(weaviate_api GET "schema")

mapfile -t MT_COLLECTIONS < <(echo "${SCHEMA_JSON}" | jq -r '.classes[] | select(.multiTenancyConfig.enabled == true) | .class' | strip_cr)

if [[ ${#MT_COLLECTIONS[@]} -eq 0 ]]; then
  echo "No multi-tenant collections found yet."
  echo "Create one with: poetry run python examples/shared_collection_schema.py"
  exit 0
fi

ALL_ROLE_NAMES=$(list_all_role_names)
TENANT_ROLES=()
while IFS= read -r name; do
  [[ "${name}" == tenant_* ]] && TENANT_ROLES+=("${name}")
done <<<"${ALL_ROLE_NAMES}"

declare -A KNOWN_TENANT_KEYS

# Sort collection names for stable output.
mapfile -t MT_COLLECTIONS_SORTED < <(printf '%s\n' "${MT_COLLECTIONS[@]}" | sort)

for coll_name in "${MT_COLLECTIONS_SORTED[@]}"; do
  echo
  echo "${coll_name}"
  printf '%*s\n' "${#coll_name}" '' | tr ' ' '-'

  TENANTS_JSON=$(weaviate_api GET "schema/${coll_name}/tenants")
  TENANT_COUNT=$(echo "${TENANTS_JSON}" | jq 'length')

  if [[ "${TENANT_COUNT}" -eq 0 ]]; then
    echo "  (no tenants yet)"
    continue
  fi

  # Sort tenants by name for stable output.
  mapfile -t TENANT_ROWS < <(echo "${TENANTS_JSON}" | jq -r 'sort_by(.name)[] | "\(.name)\t\(.activityStatus)"' | strip_cr)
  for row in "${TENANT_ROWS[@]}"; do
    tenant_name="${row%%$'\t'*}"
    status="${row##*$'\t'}"
    expected_role="tenant_${coll_name}_${tenant_name}"
    KNOWN_TENANT_KEYS["${expected_role}"]=1
    if printf '%s\n' "${TENANT_ROLES[@]}" | grep -qx "${expected_role}"; then
      role_note="${expected_role}"
    else
      role_note="(no matching role found)"
    fi
    printf "  tenant '%s'  status=%-10s  role=%s\n" "${tenant_name}" "${status}" "${role_note}"
  done
done

# Flag any tenant-scoped role that doesn't correspond to a live tenant
# (e.g. left over after a collection or tenant was deleted by hand).
ORPHANED_ROLES=()
for r in "${TENANT_ROLES[@]}"; do
  if [[ -z "${KNOWN_TENANT_KEYS[${r}]:-}" ]]; then
    ORPHANED_ROLES+=("${r}")
  fi
done

if [[ ${#ORPHANED_ROLES[@]} -gt 0 ]]; then
  echo
  echo "Warning: ${#ORPHANED_ROLES[@]} tenant-scoped role(s) with no matching tenant found:"
  for r in "${ORPHANED_ROLES[@]}"; do
    echo "  - ${r}"
  done
fi

echo
echo "Total multi-tenant collections: ${#MT_COLLECTIONS[@]}"
