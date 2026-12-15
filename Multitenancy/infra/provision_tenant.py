"""
Infra script: the ALTERNATIVE onboarding path, for when multiple clients
intentionally share one collection (same schema) and you want row-level
(object-level) isolation instead of giving each client their own collection
prefix.

Use this only for collections you have deliberately designed to be shared and
multi-tenant-enabled. For the default "give the client their own namespace"
flow, use provision_client.py instead.

Prerequisite: the target collection must already exist with
multi_tenancy_config enabled (see examples/shared_collection_schema.py for a
reference of how to create one -- this is a one-time schema decision, not
something a client does themselves).

Usage:
    poetry run python infra/provision_tenant.py --collection Documents --client acme --access read-write
"""

import argparse

from weaviate.classes.rbac import Permissions

from common import connect_as_root, validate_client_name, user_id


def tenant_name(client: str) -> str:
    return client  # keep 1:1 with client id for simplicity/auditability


def tenant_role_name(collection: str, client: str) -> str:
    return f"tenant_{collection}_{client}"


def build_permissions(collection: str, tenant: str, access: str) -> list:
    if access == "read-only":
        return [
            Permissions.data(collection=collection, tenant=tenant, read=True),
        ]
    return [
        Permissions.data(
            collection=collection, tenant=tenant, create=True, read=True, update=True, delete=True
        ),
    ]


def main():
    parser = argparse.ArgumentParser(description="Add a tenant to a shared multi-tenant collection.")
    parser.add_argument("--collection", required=True, help="Existing multi-tenant collection name")
    parser.add_argument("--client", required=True, help="Client/project id")
    parser.add_argument("--access", choices=["read-write", "read-only"], default="read-write")
    args = parser.parse_args()

    client_name = validate_client_name(args.client)
    tenant = tenant_name(client_name)
    role = tenant_role_name(args.collection, client_name)
    user = user_id(client_name)

    wc = connect_as_root()
    try:
        coll = wc.collections.get(args.collection)
        if not coll.exists():
            raise SystemExit(
                f"Collection '{args.collection}' does not exist. "
                "Create it first (with multi_tenancy_config enabled) -- "
                "this is a one-time infra/schema step, not self-serve."
            )

        # 1. Create the tenant inside the collection.
        existing_tenants = coll.tenants.get()
        if tenant in existing_tenants:
            print(f"Tenant '{tenant}' already exists in '{args.collection}'")
        else:
            coll.tenants.create(tenant)
            print(f"Created tenant '{tenant}' in collection '{args.collection}'")

        # 2. Create (or reuse) a role scoped to collection+tenant.
        if wc.roles.exists(role):
            print(f"Role '{role}' already exists, leaving permissions as-is")
        else:
            wc.roles.create(
                role_name=role,
                permissions=build_permissions(args.collection, tenant, args.access),
            )
            print(f"Created role '{role}' scoped to {args.collection}/{tenant}")

        # 3. Create (or reuse) the user and assign the role.
        if wc.users.db.get(user_id=user) is not None:
            print(f"User '{user}' already exists -- not re-printing API key.")
            api_key = None
        else:
            api_key = wc.users.db.create(user_id=user)
            print(f"Created user '{user}'")

        wc.users.db.assign_roles(user_id=user, role_names=[role])
        print(f"Assigned role '{role}' to user '{user}'")

    finally:
        wc.close()

    print("\nDone.")
    if api_key:
        print("=" * 60)
        print(f"API KEY (shown once):\n  {api_key}")
        print("=" * 60)
    print(f"Client must always pass tenant='{tenant}' on every call to '{args.collection}'.")


if __name__ == "__main__":
    main()
