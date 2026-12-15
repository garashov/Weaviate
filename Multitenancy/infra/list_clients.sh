#!/usr/bin/env bash
#
# Infra audit script: list all client namespaces currently provisioned --
# their role, scoped prefix, and which collections currently exist under it.
#
# Usage:
#   ./infra/list_clients.sh

set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
source ./common.sh

mapfile -t ALL_COLLECTIONS < <(list_all_collection_names)
ALL_ROLE_NAMES=$(list_all_role_names)

CLIENT_ROLES=()
while IFS= read -r name; do
  [[ "${name}" == client_* ]] && CLIENT_ROLES+=("${name}")
done <<<"${ALL_ROLE_NAMES}"

if [[ ${#CLIENT_ROLES[@]} -eq 0 ]]; then
  echo "No client roles found yet. Run infra/provision_client.sh to create one."
  exit 0
fi

printf "%-25s %-40s\n" "CLIENT ROLE" "COLLECTIONS MATCHING PREFIX"
printf '%s\n' "----------------------------------------------------------------------"

for role_name_ in "${CLIENT_ROLES[@]}"; do
  client="${role_name_#client_}"
  # Weaviate stores collection names with their first letter capitalized,
  # regardless of how they were created -- match that.
  prefix_literal="$(collection_name_prefix_literal "${client}")"
  matching=()
  for c in "${ALL_COLLECTIONS[@]}"; do
    if [[ "${c}" == "${prefix_literal}"* ]]; then
      matching+=("${c}")
    fi
  done
  if [[ ${#matching[@]} -eq 0 ]]; then
    printf "%-25s %-40s\n" "${role_name_}" "(none yet)"
  else
    joined=$(IFS=', '; echo "${matching[*]}")
    printf "%-25s %-40s\n" "${role_name_}" "${joined}"
  fi
done

echo
echo "Total client namespaces: ${#CLIENT_ROLES[@]}"
