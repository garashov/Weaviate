#!/usr/bin/env bash
#
# Shared helpers for infra/*.sh scripts: connecting as root/admin, the naming
# convention that enforces isolation between clients, and small curl/jq
# wrappers so the actual scripts stay readable.
#
# Requires: curl, jq. Source this file, don't execute it directly:
#   source "$(dirname "${BASH_SOURCE[0]}")/common.sh"
#
# Naming convention (enforced by convention + validated here, NOT by Weaviate
# itself -- Weaviate just matches whatever regex/prefix you give it):
#
#   Collection prefix for client "<client>"  ->  "<client>_"
#   Role name for client "<client>"          ->  "client_<client>"
#   User id for client "<client>"            ->  "svc_<client>"
#
# Keeping this in one place means every script uses the exact same prefix/
# role/user naming, so two scripts can never disagree about where one
# client's boundary is.

set -euo pipefail

# --- Load .env (same file the Python scripts use) ---------------------------
# Walk up from this file's directory to find .env (so scripts work whether
# invoked as `infra/provision_client.sh` or `./provision_client.sh` from
# inside infra/).
_COMMON_SH_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
_ENV_FILE="${_COMMON_SH_DIR}/../.env"
if [[ -f "${_ENV_FILE}" ]]; then
  set -a
  # shellcheck disable=SC1090
  source "${_ENV_FILE}"
  set +a
fi

WEAVIATE_URL="${WEAVIATE_URL:-http://localhost:8080}"
ROOT_API_KEY="${ROOT_API_KEY:-}"
# Defensive: a .env saved with Windows (CRLF) line endings would otherwise
# leak a trailing \r into these values on `source`.
WEAVIATE_URL="${WEAVIATE_URL//$'\r'/}"
ROOT_API_KEY="${ROOT_API_KEY//$'\r'/}"

if [[ -z "${ROOT_API_KEY}" ]]; then
  echo "ROOT_API_KEY not set. Copy .env.example to .env and fill it in." >&2
  exit 1
fi

for bin in curl jq; do
  if ! command -v "${bin}" >/dev/null 2>&1; then
    echo "Required tool '${bin}' not found on PATH. Install it and retry." >&2
    exit 1
  fi
done

# --- Naming convention -------------------------------------------------------

CLIENT_NAME_RE='^[a-z][a-z0-9]{1,30}$'
# Names accepted before underscores were banned. Only for managing clients that
# already exist (offboarding, key rotation) -- never for provisioning.
LEGACY_CLIENT_NAME_RE='^[a-z][a-z0-9_]{1,30}$'

validate_client_name() {
  # Enforce a safe, predictable client identifier: lowercase, starts with a
  # letter, alphanumeric only. This is what becomes the collection prefix, so
  # keep it strict -- a bad name here is a security boundary bug, not just a
  # cosmetic one.
  #
  # Underscores are NOT allowed: "_" is the separator that ends the prefix.
  # If both "acme" and "acme_eu" existed, acme's "Acme_*" permission would
  # also match "Acme_eu_*" and give acme full access to acme_eu's data.
  local client="$1"
  if [[ ! "${client}" =~ ${CLIENT_NAME_RE} ]]; then
    echo "Invalid client name '${client}'. Must match ${CLIENT_NAME_RE} (lowercase letters and numbers only, starting with a letter; no underscores, they would break isolation between clients)." >&2
    exit 1
  fi
  echo "${client}"
}

validate_existing_client_name() {
  # Like validate_client_name, but also accepts legacy names containing
  # underscores, so those clients can still be offboarded or have keys rotated.
  local client="$1"
  if [[ ! "${client}" =~ ${LEGACY_CLIENT_NAME_RE} ]]; then
    echo "Invalid client name '${client}'. Must match ${LEGACY_CLIENT_NAME_RE}." >&2
    exit 1
  fi
  echo "${client}"
}

collection_prefix() {
  # The collection-name prefix PATTERN this client is scoped to in RBAC,
  # e.g. "acme_*". Weaviate's own permission matcher capitalizes this for you
  # server-side, so this raw-case pattern is correct to send as-is.
  local client="$1"
  echo "${client}_*"
}

collection_name_prefix_literal() {
  # The literal, Weaviate-STORED-case prefix to match against real collection
  # names returned by GET /v1/schema (e.g. when grep-matching collection
  # names yourself, as deprovision_client.sh and list_clients.sh do).
  #
  # IMPORTANT: Weaviate always capitalizes the first letter of every
  # collection name server-side, no matter what case you create it with
  # (a collection created as "acme_orders" is stored, and returned by the
  # schema API, as "Acme_orders"). The RBAC permission matcher capitalizes
  # the pattern you send automatically, so collection_prefix() above is fine
  # to send as-is -- but any code here doing its OWN string matching against
  # real collection names (e.g. a `startswith` style prefix check) must use
  # THIS capitalized form, or the match will silently never succeed. This
  # mirrors infra/common.py's collection_name_prefix_literal() exactly --
  # keep both in sync if the rule ever changes.
  local client="$1"
  local prefix="${client}_"
  local first="${prefix:0:1}"
  local rest="${prefix:1}"
  echo "$(tr '[:lower:]' '[:upper:]' <<<"${first}")${rest}"
}

collection_prefix_capitalized() {
  # The prefix PATTERN to send in RBAC permission JSON (collections/data/
  # tenants "collection" fields), e.g. "Acme_*".
  #
  # IMPORTANT: the official weaviate-client Python library capitalizes the
  # first letter of the "collection" field INSIDE every permission payload
  # before sending it over the wire (see _CollectionsPermission._to_weaviate
  # / _TenantsPermission._to_weaviate in weaviate/rbac/models.py) -- it does
  # NOT rely on the server matching case-insensitively. Since we're building
  # these JSON bodies by hand here instead of going through that client
  # library, we must replicate that exact capitalization ourselves, or a
  # role's permission will silently never match any real (capitalized)
  # collection name and the client/user will get 403s on everything.
  local client="$1"
  local prefix="${client}_*"
  local first="${prefix:0:1}"
  local rest="${prefix:1}"
  echo "$(tr '[:lower:]' '[:upper:]' <<<"${first}")${rest}"
}

role_name() {
  echo "client_$1"
}

user_id() {
  echo "svc_$1"
}

# --- curl wrapper -------------------------------------------------------------

# weaviate_api METHOD PATH [JSON_BODY]
# PATH is relative to /v1, e.g. "authz/roles" or "users/db/svc_acme".
# Prints the response body on stdout. On a non-2xx status, prints the body
# to stderr and exits non-zero (so callers can just use normal bash error
# handling / set -e, rather than checking exit codes manually everywhere).
weaviate_api() {
  local method="$1"
  local path="$2"
  local body="${3:-}"
  local url="${WEAVIATE_URL%/}/v1/${path#/}"
  local tmp_body
  tmp_body="$(mktemp)"
  local http_code
  if [[ -n "${body}" ]]; then
    http_code=$(curl -sS -o "${tmp_body}" -w '%{http_code}' \
      -X "${method}" "${url}" \
      -H "Authorization: Bearer ${ROOT_API_KEY}" \
      -H "Content-Type: application/json" \
      --data-binary "${body}")
  else
    http_code=$(curl -sS -o "${tmp_body}" -w '%{http_code}' \
      -X "${method}" "${url}" \
      -H "Authorization: Bearer ${ROOT_API_KEY}")
  fi

  if [[ "${http_code}" -lt 200 || "${http_code}" -ge 300 ]]; then
    echo "Weaviate API error: ${method} ${path} -> HTTP ${http_code}" >&2
    cat "${tmp_body}" >&2
    rm -f "${tmp_body}"
    exit 1
  fi

  # Strip any \r (seen on MSYS2/Git-Bash/Windows curl builds in some
  # environments) -- a stray \r in a value we later printf/compare against
  # causes the terminal to visually overwrite text from the cursor's return
  # to column 0, which looks like a blank/missing field even though the
  # underlying string was correct all along.
  tr -d '\r' < "${tmp_body}"
  rm -f "${tmp_body}"
}

# Like weaviate_api, but treats 404 as "not found" (prints nothing, returns
# exit code 1) instead of a hard error -- useful for existence checks.
weaviate_api_optional() {
  local method="$1"
  local path="$2"
  local url="${WEAVIATE_URL%/}/v1/${path#/}"
  local tmp_body
  tmp_body="$(mktemp)"
  local http_code
  http_code=$(curl -sS -o "${tmp_body}" -w '%{http_code}' \
    -X "${method}" "${url}" \
    -H "Authorization: Bearer ${ROOT_API_KEY}")

  if [[ "${http_code}" == "404" ]]; then
    rm -f "${tmp_body}"
    return 1
  fi
  if [[ "${http_code}" -lt 200 || "${http_code}" -ge 300 ]]; then
    echo "Weaviate API error: ${method} ${path} -> HTTP ${http_code}" >&2
    cat "${tmp_body}" >&2
    rm -f "${tmp_body}"
    exit 1
  fi

  tr -d '\r' < "${tmp_body}"
  rm -f "${tmp_body}"
}

role_exists() {
  weaviate_api_optional GET "authz/roles/$1" >/dev/null
}

user_exists() {
  weaviate_api_optional GET "users/db/$1" >/dev/null
}

# Some MSYS2/Git-Bash jq.exe builds write CRLF line endings even though the
# input was already \r-free (Windows text-mode stdout) -- so any pipeline
# ending in `jq ... ` needs this applied AFTER jq, not just after curl.
# Every helper below that calls jq routes through this.
strip_cr() {
  tr -d '\r'
}

# All current collection names (schema's stored, capitalized form), one per line.
list_all_collection_names() {
  weaviate_api GET "schema" | jq -r '.classes[].class' | strip_cr
}

# All current role names, one per line.
list_all_role_names() {
  weaviate_api GET "authz/roles" | jq -r '.[].name' | strip_cr
}
