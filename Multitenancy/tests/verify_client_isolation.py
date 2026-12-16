"""
ISOLATION VERIFICATION SCRIPT (prefix/namespace model).

Proves, end-to-end against a live Weaviate cluster, that the thing you
actually care about is true: a client's credentials let them do everything
they need within their own prefix, and NOTHING outside it -- enforced by
Weaviate itself, not by convention.

This is meant to be run once after setting up a new environment (or after
any RBAC/config change) as a smoke test.

Requires root access (to provision a throwaway second client for the
cross-client check) -- so this is an INFRA script, run with ROOT_API_KEY
in .env, not a client-facing one.

Usage:
    poetry run python tests/verify_client_isolation.py --client domusai

What it checks:
    1. [POSITIVE] domusai's key can create a collection under 'domusai_*'
    2. [POSITIVE] domusai's key can insert and query data in it
    3. [NEGATIVE] domusai's key is REJECTED creating a collection outside its prefix
    4. [NEGATIVE] domusai's key is REJECTED reading a collection that belongs
       to a second, throwaway client ('<client>verify<random>', chosen so the
       two names share their beginning) provisioned just for this test
    5. [NEGATIVE] the second client's key is REJECTED reading domusai's collection
    6. [NEGATIVE] a read-only role (--access read-only) is REJECTED writing data,
       but CAN still read -- proves the access-level flag actually does something
    7. [NEGATIVE] a client name containing an underscore is refused, because
       '<client>_x' would fall inside '<client>_*'
    8. Cleans up everything it created (both clients' test collections, the
       read-only test collection, and all throwaway roles/users) -- does NOT
       touch any pre-existing collections or clients.

Exits non-zero if any check fails, so it can be wired into CI.
"""

import argparse
import os
import secrets
import sys

import weaviate
from weaviate.classes.init import Auth
from weaviate.classes.config import Property, DataType
from weaviate.exceptions import WeaviateInvalidInputError, UnexpectedStatusCodeError, InsufficientPermissionsError

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _helpers import (  # noqa: E402
    connect_as_root,
    validate_client_name,
    collection_prefix,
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


def expect_denied(fn, label: str) -> bool:
    """Run fn(); PASS only if it raises a permission/authorization error."""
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
    parser = argparse.ArgumentParser(description="Verify Weaviate multi-tenant RBAC isolation end-to-end.")
    parser.add_argument("--client", required=True, help="An already-provisioned client id to test, e.g. 'domusai'")
    parser.add_argument("--url", default="http://localhost:8080")
    args = parser.parse_args()

    client_a = validate_client_name(args.client)
    # Throwaway, always fresh. Starts with client A's name on purpose: this is the
    # closest two valid names can get, so it would expose a prefix overlap.
    client_b = f"{client_a}verify{secrets.token_hex(3)}"

    results = []
    root = connect_as_root()

    # NEGATIVE: a name that would nest inside client A's prefix must be refused.
    try:
        validate_client_name("acme_eu")
        results.append(report("Client name containing '_' is REFUSED", False, "name was accepted"))
    except SystemExit:
        results.append(report("Client name containing '_' is REFUSED", True))

    # Look up client A's existing API key is NOT possible (keys aren't retrievable
    # after creation) -- so this script asks for it, or re-provisions a fresh
    # temp user under the same role if not supplied. Simplest robust path:
    # create a short-lived verification user under client A's EXISTING role,
    # so we test the real role's permissions without needing the original key.
    verify_user_a = f"verify_{client_a}_{secrets.token_hex(3)}"
    role_a = role_name(client_a)

    try:
        if not root.roles.exists(role_a):
            sys.exit(
                f"Role '{role_a}' does not exist -- run infra/provision_client.py --client {client_a} first."
            )

        api_key_a = root.users.db.create(user_id=verify_user_a)
        root.users.db.assign_roles(user_id=verify_user_a, role_names=[role_a])

        # Second, throwaway client, to prove cross-client isolation concretely.
        role_b = role_name(client_b)
        prefix_b = collection_prefix(client_b)
        root.roles.create(role_name=role_b, permissions=build_permissions(prefix_b, "read-write"))
        user_b = user_id(client_b)
        api_key_b = root.users.db.create(user_id=user_b)
        root.users.db.assign_roles(user_id=user_b, role_names=[role_b])

        print(f"\nTesting isolation between '{client_a}' and throwaway client '{client_b}'\n")

        client_a_conn = connect_as(args.url, api_key_a)
        client_b_conn = connect_as(args.url, api_key_b)

        coll_a = f"{client_a}_verify_isolation"
        coll_b = f"{client_b}_verify_isolation"

        try:
            # 1. POSITIVE: client A creates a collection in its own prefix
            def create_a():
                client_a_conn.collections.create(
                    name=coll_a, properties=[Property(name="text", data_type=DataType.TEXT)]
                )
            try:
                create_a()
                results.append(report(f"'{client_a}' can create a collection under its own prefix", True))
            except Exception as e:  # noqa: BLE001
                results.append(report(f"'{client_a}' can create a collection under its own prefix", False, str(e)[:160]))

            # 2. POSITIVE: client A can insert + query its own data
            try:
                tbl = client_a_conn.collections.get(coll_a)
                tbl.data.insert({"text": "isolation check"})
                found = tbl.query.fetch_objects(limit=1)
                results.append(report(f"'{client_a}' can insert/read its own data", len(found.objects) == 1))
            except Exception as e:  # noqa: BLE001
                results.append(report(f"'{client_a}' can insert/read its own data", False, str(e)[:160]))

            # 3. NEGATIVE: client A tries to create a collection OUTSIDE its prefix
            results.append(
                expect_denied(
                    lambda: client_a_conn.collections.create(
                        name=f"{client_b}_should_not_be_allowed",
                        properties=[Property(name="text", data_type=DataType.TEXT)],
                    ),
                    f"'{client_a}' is REJECTED creating a collection outside its prefix",
                )
            )

            # Create client B's own collection (as root, so the negative read
            # check below is testing read access, not collection existence).
            root.collections.create(name=coll_b, properties=[Property(name="text", data_type=DataType.TEXT)])
            root.collections.get(coll_b).data.insert({"text": "client b secret data"})

            # 4. NEGATIVE: client A tries to read client B's collection
            def read_b_as_a():
                client_a_conn.collections.get(coll_b).query.fetch_objects(limit=1)
            results.append(
                expect_denied(read_b_as_a, f"'{client_a}' is REJECTED reading '{client_b}'s collection")
            )

            # 5. NEGATIVE: client B tries to read client A's collection
            def read_a_as_b():
                client_b_conn.collections.get(coll_a).query.fetch_objects(limit=1)
            results.append(
                expect_denied(read_a_as_b, f"'{client_b}' is REJECTED reading '{client_a}'s collection")
            )

        finally:
            client_a_conn.close()
            client_b_conn.close()

            # --- Cleanup: remove everything this script created so far ---
            print("\nCleaning up test artifacts...")
            for coll in (coll_a, coll_b):
                if root.collections.exists(coll):
                    root.collections.delete(coll)
                    print(f"  deleted collection '{coll}'")

        # 6. NEGATIVE: a read-only role (same prefix) can read but not write.
        ro_role = f"{role_a}_ro_verify"
        ro_user = f"verify_ro_{client_a}_{secrets.token_hex(3)}"
        coll_ro = f"{client_a}_verify_readonly"
        conn_ro = None
        try:
            root.roles.create(role_name=ro_role, permissions=build_permissions(collection_prefix(client_a), "read-only"))
            api_key_ro = root.users.db.create(user_id=ro_user)
            root.users.db.assign_roles(user_id=ro_user, role_names=[ro_role])

            # Seed the collection as root (read-only role can't create collections).
            root.collections.create(name=coll_ro, properties=[Property(name="text", data_type=DataType.TEXT)])
            root.collections.get(coll_ro).data.insert({"text": "seed data"})

            conn_ro = connect_as(args.url, api_key_ro)

            def write_as_readonly():
                conn_ro.collections.get(coll_ro).data.insert({"text": "should not be allowed"})
            results.append(expect_denied(write_as_readonly, f"'{client_a}' read-only role is REJECTED writing data"))

            try:
                found = conn_ro.collections.get(coll_ro).query.fetch_objects(limit=5)
                results.append(report(f"'{client_a}' read-only role CAN still read data", len(found.objects) >= 1))
            except Exception as e:  # noqa: BLE001
                results.append(report(f"'{client_a}' read-only role CAN still read data", False, str(e)[:160]))

        finally:
            if conn_ro is not None:
                conn_ro.close()
            if root.collections.exists(coll_ro):
                root.collections.delete(coll_ro)
                print(f"  deleted collection '{coll_ro}'")
            if root.users.db.get(user_id=ro_user) is not None:
                root.users.db.delete(user_id=ro_user)
            if root.roles.exists(ro_role):
                root.roles.delete(role_name=ro_role)

    finally:
        # Remove the throwaway verification users/role, but NEVER the
        # client's real role/user -- only the extra verify_* user we made.
        if root.users.db.get(user_id=verify_user_a) is not None:
            root.users.db.delete(user_id=verify_user_a)
        if root.users.db.get(user_id=user_id(client_b)) is not None:
            root.users.db.delete(user_id=user_id(client_b))
        if root.roles.exists(role_name(client_b)):
            root.roles.delete(role_name=role_name(client_b))
        root.close()

    print()
    passed = sum(1 for r in results if r)
    total = len(results)
    print(f"{passed}/{total} checks passed")

    if passed != total:
        sys.exit(1)
    print("\nAll isolation checks passed -- RBAC is enforcing boundaries correctly.")


if __name__ == "__main__":
    main()
