"""
Infra script: onboard a new client/project with its own self-serve "namespace".

This is the primary onboarding path (the Postgres-schema analogue): the client
is granted a collection-name PREFIX, e.g. "acme_*". From that point on they can
create, read, update and delete as many collections as they like, as long as
the name starts with their prefix -- with zero further infra involvement.

Usage:
    poetry run python infra/provision_client.py --client acme --access read-write
    poetry run python infra/provision_client.py --client acme --access read-only

Run once per client/project. Re-running is safe (idempotent): it will reuse
the existing role/user if they already exist, but will NOT print a new API key
for an existing user (the key is shown only once, at creation time) -- use
infra/rotate_client_key.py-style logic (client.users.db.rotate_key) if the key
needs to be rotated.
"""

import argparse

from weaviate.classes.rbac import Permissions
from weaviate.exceptions import WeaviateInvalidInputError

from common import connect_as_root, validate_client_name, collection_prefix, role_name, user_id


def build_permissions(prefix: str, access: str) -> list:
    """
    access="read-write" (default): client can freely create/read/update/delete
        collections matching the prefix, and create/read/update/delete data
        and tenants within them. This is the "no infra ticket per collection"
        mode.
    access="read-only": client can only read existing collections/data under
        the prefix (e.g. for an analytics/reporting consumer).
    """
    if access == "read-only":
        return [
            Permissions.collections(
                collection=prefix,
                read_config=True,
            ),
            Permissions.data(
                collection=prefix,
                read=True,
            ),
            Permissions.tenants(
                collection=prefix,
                read=True,
            ),
        ]

    # read-write: full self-serve within the prefix
    return [
        Permissions.collections(
            collection=prefix,
            read_config=True,
            create_collection=True,
            update_config=True,
            delete_collection=True,
        ),
        Permissions.data(
            collection=prefix,
            create=True,
            read=True,
            update=True,
            delete=True,
        ),
        Permissions.tenants(
            collection=prefix,
            create=True,
            read=True,
            update=True,
            delete=True,
        ),
    ]


def main():
    parser = argparse.ArgumentParser(description="Onboard a new Weaviate client namespace.")
    parser.add_argument("--client", required=True, help="Client/project id, e.g. 'acme'")
    parser.add_argument(
        "--access",
        choices=["read-write", "read-only"],
        default="read-write",
        help="Permission level for the client's own prefix (default: read-write)",
    )
    args = parser.parse_args()

    client_name = validate_client_name(args.client)
    prefix = collection_prefix(client_name)
    role = role_name(client_name)
    user = user_id(client_name)

    print(f"Provisioning client '{client_name}'")
    print(f"  collection prefix : {prefix}")
    print(f"  role              : {role}")
    print(f"  user              : {user}")
    print(f"  access level      : {args.access}")

    wc = connect_as_root()
    try:
        # 1. Create (or reuse) the role scoped to this client's prefix.
        if wc.roles.exists(role):
            print(f"  -> role '{role}' already exists, leaving permissions as-is")
        else:
            permissions = build_permissions(prefix, args.access)
            wc.roles.create(role_name=role, permissions=permissions)
            print(f"  -> created role '{role}' scoped to '{prefix}'")

        # 2. Create (or reuse) the dedicated user for this client.
        existing_users = wc.users.db.list_all()
        if any(u.user_id == user for u in existing_users):
            print(f"  -> user '{user}' already exists -- NOT re-printing API key.")
            print("     If the key was lost, rotate it with:")
            print(f"       client.users.db.rotate_key(user_id='{user}')")
            api_key = None
        else:
            api_key = wc.users.db.create(user_id=user)
            print(f"  -> created user '{user}'")

        # 3. Assign the role to the user.
        wc.users.db.assign_roles(user_id=user, role_names=[role])
        print(f"  -> assigned role '{role}' to user '{user}'")

    finally:
        wc.close()

    print("\nDone.")
    if api_key:
        print("=" * 60)
        print(f"API KEY (shown once -- store in secrets manager now):\n  {api_key}")
        print("=" * 60)
    print(f"\nHand the client team:")
    print(f"  - Weaviate URL")
    print(f"  - the API key above" if api_key else "  - their existing API key")
    print(f"  - their collection prefix: '{client_name}_'")
    print(f"  - examples/client_usage_example.py as a starting template")


if __name__ == "__main__":
    main()
