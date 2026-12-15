"""
ISOLATION VERIFICATION SCRIPT (shared-collection / tenant model).

Proves, end-to-end against a live Weaviate cluster, that the OTHER isolation
mechanism in this project -- tenants inside one shared, multi-tenant-enabled
collection -- actually enforces boundaries, the same way
verify_isolation.py proves it for the prefix/namespace model.

This is fully self-contained: it creates its own throwaway multi-tenant
collection, two throwaway tenants + roles + users, runs the checks, and
deletes everything (including the collection) at the end. Safe to run
any time; never touches your real collections or clients.

Requires root access (ROOT_API_KEY in .env) -- this is an infra/verification
script, not something you give to a client team.

Usage:
    poetry run python tests/verify_tenant_isolation.py

What it checks:
    1. [SETUP] Creates a fresh multi-tenant collection and two tenants in it
       (using the same permission shapes as infra/provision_tenant.sh, kept
       in sync via tests/_helpers.py)
    2. [POSITIVE] tenant A's key can insert/read data in its own tenant
    3. [NEGATIVE] tenant A's key is REJECTED reading tenant B's data in the
       SAME collection (the core tenant-model promise: isolation is enforced
       per-row inside one collection, not just per-collection)
    4. [NEGATIVE] tenant B's key is REJECTED reading tenant A's data
    5. [NEGATIVE] a read-only tenant role is REJECTED writing data
    6. Cleans up: deletes both roles/users, deletes the whole test collection
       (which removes both tenants with it)

Exits non-zero if any check fails.
"""

import os
import secrets
import sys

import weaviate
from weaviate.classes.init import Auth
from weaviate.classes.config import Configure, Property, DataType
from weaviate.exceptions import WeaviateInvalidInputError, UnexpectedStatusCodeError, InsufficientPermissionsError

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _helpers import (  # noqa: E402
    connect_as_root,
    tenant_role_name,
    build_tenant_permissions as build_permissions,
)


PASS = "PASS"
FAIL = "FAIL"


def report(label: str, ok: bool, detail: str = "") -> bool:
    status = PASS if ok else FAIL
    line = f"[{status}] {label}"
    if detail:
        line += f" -- {detail}"
    print(line)
    return ok


def connect_as(url: str, api_key: str) -> weaviate.WeaviateClient:
    host = url.replace("http://", "").replace("https://", "").split(":")[0]
    http_port = int(url.rsplit(":", 1)[-1])
    return weaviate.connect_to_custom(
        http_host=host,
        http_port=http_port,
        http_secure=url.startswith("https"),
        grpc_host=host,
        grpc_port=50051,
        grpc_secure=False,
        auth_credentials=Auth.api_key(api_key),
    )


def expect_denied(fn, label: str) -> bool:
    try:
        fn()
    except (InsufficientPermissionsError, UnexpectedStatusCodeError, WeaviateInvalidInputError) as e:
        msg = str(e)
        if "403" in msg or "permission" in msg.lower() or "forbidden" in msg.lower():
            return report(label, True, "correctly rejected")
        return report(label, False, f"rejected, but unexpected error shape: {msg[:120]}")
    except Exception as e:  # noqa: BLE001
        return report(label, False, f"rejected, but unexpected exception type {type(e).__name__}: {e}")
    return report(label, False, "NOT rejected -- this call should have failed and did not")


def main():
    url = "http://localhost:8080"
    suffix = secrets.token_hex(3)
    collection_name = f"VerifyTenantModel{suffix}"
    tenant_a = f"tenanta{suffix}"
    tenant_b = f"tenantb{suffix}"
    user_a = f"verify_tenant_a_{suffix}"
    user_b = f"verify_tenant_b_{suffix}"
    user_ro = f"verify_tenant_ro_{suffix}"
    role_a = tenant_role_name(collection_name, tenant_a)
    role_b = tenant_role_name(collection_name, tenant_b)
    role_ro = tenant_role_name(collection_name, tenant_a) + "_ro"

    results = []
    root = connect_as_root()

    try:
        print(f"Setting up throwaway multi-tenant collection '{collection_name}' "
              f"with tenants '{tenant_a}' and '{tenant_b}'\n")

        # 1. SETUP: create the shared multi-tenant collection (one-time schema step).
        root.collections.create(
            name=collection_name,
            multi_tenancy_config=Configure.multi_tenancy(enabled=True),
            properties=[Property(name="content", data_type=DataType.TEXT)],
        )
        coll = root.collections.get(collection_name)
        coll.tenants.create(tenant_a)
        coll.tenants.create(tenant_b)
        results.append(report("Created multi-tenant collection with 2 tenants", True))

        # Roles + users: tenant A (read-write), tenant B (read-write), and a
        # separate read-only role also scoped to tenant A, to test access-level
        # enforcement within the tenant model too.
        root.roles.create(role_name=role_a, permissions=build_permissions(collection_name, tenant_a, "read-write"))
        root.roles.create(role_name=role_b, permissions=build_permissions(collection_name, tenant_b, "read-write"))
        root.roles.create(role_name=role_ro, permissions=build_permissions(collection_name, tenant_a, "read-only"))

        api_key_a = root.users.db.create(user_id=user_a)
        root.users.db.assign_roles(user_id=user_a, role_names=[role_a])
        api_key_b = root.users.db.create(user_id=user_b)
        root.users.db.assign_roles(user_id=user_b, role_names=[role_b])
        api_key_ro = root.users.db.create(user_id=user_ro)
        root.users.db.assign_roles(user_id=user_ro, role_names=[role_ro])

        conn_a = connect_as(url, api_key_a)
        conn_b = connect_as(url, api_key_b)
        conn_ro = connect_as(url, api_key_ro)

        try:
            # 2. POSITIVE: tenant A writes + reads its own tenant's data.
            try:
                tbl_a = conn_a.collections.get(collection_name).with_tenant(tenant_a)
                tbl_a.data.insert({"content": "tenant a's private data"})
                found = tbl_a.query.fetch_objects(limit=5)
                results.append(report("Tenant A can insert/read its own tenant data", len(found.objects) == 1))
            except Exception as e:  # noqa: BLE001
                results.append(report("Tenant A can insert/read its own tenant data", False, str(e)[:160]))

            # Seed tenant B's data as root, so the negative read check below
            # tests access control, not "there's nothing there to read".
            root.collections.get(collection_name).with_tenant(tenant_b).data.insert(
                {"content": "tenant b's private data"}
            )

            # 3. NEGATIVE: tenant A's key tries to read tenant B's tenant (SAME collection).
            def read_b_as_a():
                conn_a.collections.get(collection_name).with_tenant(tenant_b).query.fetch_objects(limit=5)
            results.append(
                expect_denied(read_b_as_a, "Tenant A's key is REJECTED reading tenant B's data (same collection)")
            )

            # 4. NEGATIVE: tenant B's key tries to read tenant A's tenant.
            def read_a_as_b():
                conn_b.collections.get(collection_name).with_tenant(tenant_a).query.fetch_objects(limit=5)
            results.append(
                expect_denied(read_a_as_b, "Tenant B's key is REJECTED reading tenant A's data (same collection)")
            )

            # 5. NEGATIVE: the read-only role (scoped to tenant A) tries to write.
            def write_as_readonly():
                conn_ro.collections.get(collection_name).with_tenant(tenant_a).data.insert(
                    {"content": "should not be allowed"}
                )
            results.append(
                expect_denied(write_as_readonly, "Read-only tenant role is REJECTED writing data")
            )

        finally:
            conn_a.close()
            conn_b.close()
            conn_ro.close()

    finally:
        print("\nCleaning up test artifacts...")
        if root.collections.exists(collection_name):
            root.collections.delete(collection_name)
            print(f"  deleted collection '{collection_name}' (and both its tenants)")
        for u in (user_a, user_b, user_ro):
            if root.users.db.get(user_id=u) is not None:
                root.users.db.delete(user_id=u)
        for r in (role_a, role_b, role_ro):
            if root.roles.exists(r):
                root.roles.delete(role_name=r)
        root.close()

    print()
    passed = sum(1 for r in results if r)
    total = len(results)
    print(f"{passed}/{total} checks passed")

    if passed != total:
        sys.exit(1)
    print("\nAll tenant-model isolation checks passed.")


if __name__ == "__main__":
    main()
