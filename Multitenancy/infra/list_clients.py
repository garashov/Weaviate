"""
Infra audit script: list all client namespaces currently provisioned --
their role, scoped prefix, and which collections currently exist under it.

Usage:
    poetry run python infra/list_clients.py
"""

from common import connect_as_root, collection_name_prefix_literal


def main():
    wc = connect_as_root()
    try:
        all_collections = wc.collections.list_all()
        all_roles = wc.roles.list_all()

        client_roles = {name: r for name, r in all_roles.items() if name.startswith("client_")}

        if not client_roles:
            print("No client roles found yet. Run infra/provision_client.py to create one.")
            return

        print(f"{'CLIENT ROLE':<25} {'COLLECTIONS MATCHING PREFIX':<40}")
        print("-" * 70)
        for role_name_, role in client_roles.items():
            client = role_name_.removeprefix("client_")
            # Weaviate stores collection names with their first letter
            # capitalized, regardless of how they were created -- match that.
            prefix_literal = collection_name_prefix_literal(client)
            matching = [c for c in all_collections if c.startswith(prefix_literal)]
            print(f"{role_name_:<25} {', '.join(matching) if matching else '(none yet)'}")

        print(f"\nTotal client namespaces: {len(client_roles)}")

    finally:
        wc.close()


if __name__ == "__main__":
    main()
