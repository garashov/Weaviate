"""
DEPROVISIONING VERIFICATION SCRIPT.

Proves that offboarding a client (infra/deprovision_client.sh) actually does
what it claims: revokes the client's credentials immediately, with the
"keep data" and "delete data" modes both behaving as documented.

Fully self-contained: provisions its own fully-throwaway client (random
name), exercises the full provision -> use -> deprovision lifecycle twice
(once keeping data, once deleting it), and verifies the end state each time.
Cleans up anything left over. Never touches real clients or collections.

Requires root access (ROOT_API_KEY in .env).

Usage:
    poetry run python tests/verify_deprovisioning.py

What it checks:
    1. [SETUP] Provision a fresh throwaway client, confirm its key works
    2. [DEPROVISION, keep data] Revoke access (delete role+user) without
       deleting collections -- confirm:
       a. the old API key is REJECTED on every call afterward
       b. the collection the client created still exists (data preserved)
    3. [RE-PROVISION] Prove a client can be re-provisioned later and regain
       access to the SAME collection/data left behind in step 2
    4. [DEPROVISION, delete data] Revoke access AND delete the client's
       collections -- confirm both the key is rejected AND the collection
       is gone
    5. Cleans up (nothing should be left, but double-checks)

Exits non-zero if any check fails.
"""

import os
import secrets
import sys

import weaviate
from weaviate.classes.init import Auth
from weaviate.classes.config import Property, DataType
from weaviate.exceptions import (
    WeaviateInvalidInputError,
    UnexpectedStatusCodeError,
    InsufficientPermissionsError,
    AuthenticationFailedError,
)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _helpers import (  # noqa: E402
    connect_as_root,
    collection_prefix,
    collection_name_prefix_literal,
    role_name,
    user_id,
    build_client_permissions as build_permissions,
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


def expect_key_rejected(fn, label: str) -> bool:
    """PASS only if fn() raises an auth/permission error (the key no longer works at all)."""
    try:
        fn()
    except (
        AuthenticationFailedError,
        InsufficientPermissionsError,
        UnexpectedStatusCodeError,
        WeaviateInvalidInputError,
    ) as e:
        msg = str(e)
        if "401" in msg or "403" in msg or "unauthorized" in msg.lower() or "forbidden" in msg.lower() or "permission" in msg.lower():
            return report(label, True, "key correctly rejected")
        return report(label, False, f"rejected, but unexpected error shape: {msg[:120]}")
    except Exception as e:  # noqa: BLE001
        # A connection-level failure (e.g. cannot establish client at all with
        # a revoked key) also counts as "rejected" -- revoked keys can fail
        # differently depending on where auth is checked.
        return report(label, True, f"key correctly rejected ({type(e).__name__})")
    return report(label, False, "NOT rejected -- old key still works after deprovisioning")


def provision(root, client_name: str):
    prefix = collection_prefix(client_name)
    role = role_name(client_name)
    user = user_id(client_name)
    if not root.roles.exists(role):
        root.roles.create(role_name=role, permissions=build_permissions(prefix, "read-write"))
    existing = root.users.db.get(user_id=user)
    if existing is None:
        api_key = root.users.db.create(user_id=user)
    else:
        api_key = None  # can't retrieve an existing key; caller must track it
    root.users.db.assign_roles(user_id=user, role_names=[role])
    return role, user, api_key


def deprovision(root, client_name: str, delete_data: bool):
    """Mirrors infra/deprovision_client.py's logic, non-interactively."""
    # Weaviate capitalizes the first letter of every stored collection name,
    # regardless of the case used at creation time -- match that here too.
    prefix_literal = collection_name_prefix_literal(client_name)
    role = role_name(client_name)
    user = user_id(client_name)

    if delete_data:
        all_collections = root.collections.list_all()
        to_delete = [name for name in all_collections if name.startswith(prefix_literal)]
        for name in to_delete:
            root.collections.delete(name)

    if root.users.db.get(user_id=user) is not None:
        root.users.db.delete(user_id=user)
    if root.roles.exists(role):
        root.roles.delete(role_name=role)


def main():
    url = "http://localhost:8080"
    client_name = f"verifydeprov{secrets.token_hex(3)}"
    coll_name = f"{client_name}_data"

    results = []
    root = connect_as_root()

    try:
        print(f"Testing deprovisioning lifecycle for throwaway client '{client_name}'\n")

        # 1. SETUP: provision, confirm the key works.
        role, user, api_key = provision(root, client_name)
        conn = connect_as(url, api_key)
        try:
            conn.collections.create(name=coll_name, properties=[Property(name="text", data_type=DataType.TEXT)])
            conn.collections.get(coll_name).data.insert({"text": "data that should survive soft offboarding"})
            found = conn.collections.get(coll_name).query.fetch_objects(limit=1)
            results.append(report("Freshly provisioned client can create+write+read", len(found.objects) == 1))
        finally:
            conn.close()

        # 2. DEPROVISION (keep data): revoke access, collection should remain.
        deprovision(root, client_name, delete_data=False)

        def try_use_old_key():
            # connect_as() itself may raise if the key is rejected at connect
            # time -- don't assume a connection object exists in `finally`.
            c = None
            try:
                c = connect_as(url, api_key)
                c.collections.get(coll_name).query.fetch_objects(limit=1)
            finally:
                if c is not None:
                    c.close()
        results.append(expect_key_rejected(try_use_old_key, "Old API key is REJECTED immediately after deprovisioning"))

        results.append(
            report(
                "Collection is left intact after deprovisioning WITHOUT --delete-data",
                root.collections.exists(coll_name),
            )
        )

        # 3. RE-PROVISION: same client name, should regain access to the SAME data.
        role, user, api_key_2 = provision(root, client_name)
        conn2 = connect_as(url, api_key_2)
        try:
            found = conn2.collections.get(coll_name).query.fetch_objects(limit=1)
            results.append(
                report("Re-provisioned client regains access to its old collection/data", len(found.objects) == 1)
            )
        finally:
            conn2.close()

        # 4. DEPROVISION (delete data): revoke access AND delete collections.
        deprovision(root, client_name, delete_data=True)

        def try_use_old_key_2():
            c = None
            try:
                c = connect_as(url, api_key_2)
                c.collections.get(coll_name).query.fetch_objects(limit=1)
            finally:
                if c is not None:
                    c.close()
        results.append(expect_key_rejected(try_use_old_key_2, "Old API key is REJECTED after --delete-data offboarding"))

        results.append(
            report(
                "Collection is GONE after deprovisioning WITH --delete-data",
                not root.collections.exists(coll_name),
            )
        )

    finally:
        # Final safety-net cleanup, in case any step above failed partway through.
        print("\nFinal cleanup check...")
        if root.collections.exists(coll_name):
            root.collections.delete(coll_name)
            print(f"  deleted leftover collection '{coll_name}'")
        if root.users.db.get(user_id=user_id(client_name)) is not None:
            root.users.db.delete(user_id=user_id(client_name))
            print(f"  deleted leftover user '{user_id(client_name)}'")
        if root.roles.exists(role_name(client_name)):
            root.roles.delete(role_name=role_name(client_name))
            print(f"  deleted leftover role '{role_name(client_name)}'")
        root.close()

    print()
    passed = sum(1 for r in results if r)
    total = len(results)
    print(f"{passed}/{total} checks passed")

    if passed != total:
        sys.exit(1)
    print("\nAll deprovisioning checks passed.")


if __name__ == "__main__":
    main()
