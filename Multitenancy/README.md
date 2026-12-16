# Weaviate Multi-Tenancy — Infra & Usage Guide

This project sets up **one shared Weaviate cluster** that serves many clients/projects,
the same way we run Postgres and Redis: one common resource, with isolation per
client enforced by Weaviate itself (not by convention).

It answers two separate needs:

1. **Infra**: provision a new client/project ("namespace") once — a few minutes, no manual access wiring.
2. **End users**: connect with the credentials they were given and work freely — create
   collections, read/write data — with zero chance of touching another client's data,
   and no further infra involvement for day-to-day work.

---

## How isolation works here

Weaviate has no "schema" layer like Postgres. The two building blocks we use instead:

| Concept | What it is | Who manages it |
|---|---|---|
| **Collection name prefix** (e.g. `acme_*`) | A client/project's "namespace". RBAC roles are scoped to a regex/prefix over collection names. | Infra defines the prefix once per client. The client then creates/manages any collection under their own prefix freely. |
| **Tenant** (optional, inside a collection) | A finer-grained partition *within* a collection, for when many clients/services share the exact same schema (e.g. one shared `Documents` collection used by all). | Either infra or the client, depending on who owns that collection. |

**We default to the prefix model** (`infra/provision_client.sh`) because it mirrors
your Postgres experience most closely: give a client `acme_*`, and they can create as
many collections as they want under it, no tickets, no admin involvement — isolation is
enforced by Weaviate's RBAC regex match on collection name, exactly like a GRANT boundary.

The tenant model (`infra/provision_tenant.sh`) is included too, for the specific case
where several clients intentionally share **one** collection/schema and you want
row-level (object-level) isolation instead of separate collections per client.

You will likely use the prefix model by default and the tenant model only for shared-schema services.

**Client names cannot contain underscores** (lowercase letters and digits only, e.g.
`acmeeu`, not `acme_eu`). The underscore marks the end of the prefix: if `acme` and
`acme_eu` both existed, `acme`'s permission on `Acme_*` would also cover `Acme_eu_*`.
The provisioning scripts refuse such names. Clients created before this rule can still
be offboarded or have their key rotated, but `acme` keeps access to `acme_eu`'s data
until one of the two is migrated to a new name.

**One Weaviate quirk to know:** Weaviate always capitalizes the first letter of every
collection name internally (e.g. a collection created as `acme_orders` is stored and
returned by the API as `Acme_orders`), regardless of the case you create it with. The
RBAC permission builders handle this automatically (`infra/common.sh`'s
`collection_prefix_capitalized()` for the permission JSON itself, and
`collection_name_prefix_literal()` for manual string-matching), so it never affects
isolation — but if you ever write your own script that does manual string-matching
against collection names, use one of those helpers, not a raw lowercase prefix, or
the match will silently find nothing.

---

## Folder layout

```
Multitenancy/
├── README.md                      <- this file
├── docker-compose.yaml            <- Weaviate with API-key auth + RBAC enabled
├── .env.example                   <- root/admin credentials template
├── infra/                         <- bash + curl, no Python -- deps are just bash/curl/jq
│   ├── common.sh                  <- shared config loading, naming-convention helpers, curl wrapper
│   ├── provision_client.sh        <- (default) create a client namespace: role + user + API key, scoped to a collection-name prefix
│   ├── deprovision_client.sh      <- revoke a client: delete user, delete role, optionally delete their collections
│   ├── rotate_client_key.sh       <- issue a client a new API key, invalidating the old one
│   ├── list_clients.sh            <- audit the PREFIX model: list all client roles/users and the collections matching their prefix
│   ├── provision_tenant.sh        <- (alternative) add a tenant to an existing shared collection + scoped role/user
│   ├── deprovision_tenant.sh      <- revoke a tenant: delete user, delete role, optionally delete the tenant's data
│   └── list_tenants.sh            <- audit the TENANT model: list all multi-tenant collections, their tenants, and matching roles
├── tests/                        <- infra-run verification scripts (root access required, self-contained, safe to re-run)
│   ├── _helpers.py                <- naming-convention + permission-shape helpers, kept in lockstep with infra/*.sh (not an infra script itself)
│   ├── verify_client_isolation.py <- proves the prefix model's RBAC isolation + read-only access level actually work
│   ├── verify_tenant_isolation.py <- proves the tenant model's isolation + read-only access level actually work
│   └── verify_deprovisioning.py   <- proves offboarding revokes access and the --delete-data flag behaves correctly
├── examples/                      <- client-facing reference scripts, handed to client teams or used for one-time schema setup
│   ├── client_usage_example.py    <- what a client team runs: connect with their key, create a collection, insert/query data
│   ├── tenant_usage_example.py    <- usage example for the shared-collection/tenant model
│   └── shared_collection_schema.py <- one-time schema setup for the tenant model (infra/schema-owner run, not client-facing)
└── notebooks/                     <- (existing, from Intro) kept for reference, unrelated to multitenancy
```

`infra/` is pure bash (+ `curl` + `jq`) by design — it's the one folder an infra operator
without a Python environment still needs to run day to day. `tests/` and `examples/`
stay Python (they use the `weaviate-client` SDK to exercise the cluster the same way a
client application would); `tests/_helpers.py` holds just the handful of naming/permission
helpers those scripts need, re-implemented in Python from the same logic as
`infra/common.sh` — it is not a copy of the old `infra/*.py` scripts, which no longer exist.

---

## Quickstart

### 1. Infra: start the cluster

```bash
cp .env.example .env    # fill in a strong root key
docker compose up -d
```

This brings up Weaviate with API-key auth and RBAC enabled, and a `root` admin user
bound to the key you set in `.env`. See `docker-compose.yaml` comments for details.

### 2. Infra: onboard a new client

```bash
chmod +x infra/*.sh     # one-time, after cloning
./infra/provision_client.sh --client acme --access read-write
```

This:
- creates a role scoped to collections matching `acme_*` (as `Acme_*` in the actual RBAC permission, per the capitalization quirk above)
- creates a dedicated Weaviate user for the client
- assigns the role to the user
- prints the **API key** (shown once — store it in your secrets manager)

Hand the client team: Weaviate URL + this API key + their prefix (`acme_`).

### 3. Infra: run the checks (recommended after first setup, and after any RBAC/version change)

```bash
python tests/verify_client_isolation.py
```
Proves, against the live cluster, that a throwaway client's credentials can
create/read/write within its own prefix and are **rejected** everywhere else —
including against a second, throwaway client it provisions and cleans up
automatically just for this test. Also checks that `--access read-only` roles can
read but not write. Safe to run any time; cleans up after itself.

```bash
python tests/verify_tenant_isolation.py
```
Only needed if you plan to use the tenant model. Fully self-contained: creates its
own throwaway multi-tenant collection with two tenants, proves a tenant's key can
only see its own tenant's data within that shared collection (isolation *within one
collection*, not just across collections), proves a read-only tenant role can't
write, then deletes everything it made. No arguments needed.

```bash
python tests/verify_deprovisioning.py
```
Provisions a throwaway client, confirms it works, deprovisions it without
`--delete-data` and confirms the old key is rejected while the collection survives,
re-provisions the same client and confirms it regains access to that same data, then
deprovisions again with data deletion and confirms both the key is rejected and the
collection is gone. No arguments, cleans up after itself either way.

### 4. Client team: use it, freely, no further infra involvement

```bash
python examples/client_usage_example.py
```

This is the reference example to hand to any client team. They edit the client
prefix/key via environment variables and otherwise never touch infra scripts or the
`tests/` folder. They can create new collections (as long as the name starts with
their prefix), insert, query, and delete data — all self-serve.

### 5. Infra: rotate a client's API key

```bash
./infra/rotate_client_key.sh --client acme
```

Issues a new key for the client's existing user and invalidates the old one
immediately. Use this for routine key rotation or if a key is suspected leaked —
it does not touch the client's role, collections, or data.

### 6. Infra: offboard a client

```bash
./infra/deprovision_client.sh --client acme --delete-data
```

Omit `--delete-data` to revoke access only, leaving the client's collections intact
(e.g. for a temporary suspension you may want to reverse later).

### 7. Infra: tenant model (only if you're using a shared collection)

```bash
python examples/shared_collection_schema.py    # one-time: create the shared collection
./infra/provision_tenant.sh --collection Documents --client acme --access read-write
./infra/deprovision_tenant.sh --collection Documents --client acme --delete-data
```

### 8. Infra: audit what's currently provisioned

```bash
./infra/list_clients.sh     # prefix model: client -> role -> matching collections
./infra/list_tenants.sh     # tenant model: multi-tenant collection -> tenants -> matching role, flags orphaned roles
```

Two separate scripts, not one, because the two models have genuinely different
shapes to audit — forcing them into one script/flag would just hide that distinction.

---

## Reference: what to hand to each client team

- Weaviate endpoint URL
- Their API key (generated once in step 2 — cannot be retrieved again, only rotated via step 5)
- Their collection prefix (e.g. `acme_`)
- `examples/client_usage_example.py` as a starting template

That's the entire interface they need. They should never need infra's scripts, the
`tests/` folder, the root key, or knowledge of RBAC internals.
