"""
Infra script: offboard a client. Revokes access; optionally deletes their data.

Usage:
    poetry run python infra/deprovision_client.py --client acme
        -> revokes access (deletes user + role) but LEAVES their collections intact

    poetry run python infra/deprovision_client.py --client acme --delete-data
        -> also deletes every collection matching the client's prefix (destructive, asks to confirm)
"""

import argparse

from common import (
    connect_as_root,
    validate_client_name,
    collection_prefix,
    collection_name_prefix_literal,
    role_name,
    user_id,
)


def main():
    parser = argparse.ArgumentParser(description="Offboard a Weaviate client.")
    parser.add_argument("--client", required=True)
    parser.add_argument(
        "--delete-data",
        action="store_true",
        help="Also permanently delete all collections under this client's prefix.",
    )
    args = parser.parse_args()

    client_name = validate_client_name(args.client)
    prefix_wildcard = collection_prefix(client_name)
    # NOTE: Weaviate always capitalizes the first letter of stored collection
    # names, so the literal prefix used for manual string matching below must
    # match that capitalization, not the raw lowercase client name.
    prefix_literal = collection_name_prefix_literal(client_name)
    role = role_name(client_name)
    user = user_id(client_name)

    wc = connect_as_root()
    try:
        if args.delete_data:
            all_collections = wc.collections.list_all()
            to_delete = [name for name in all_collections if name.startswith(prefix_literal)]
            if to_delete:
                print(f"About to PERMANENTLY DELETE {len(to_delete)} collection(s):")
                for name in to_delete:
                    print(f"  - {name}")
                confirm = input("Type the client name again to confirm deletion: ")
                if confirm != client_name:
                    print("Confirmation did not match. Aborting data deletion.")
                else:
                    for name in to_delete:
                        wc.collections.delete(name)
                        print(f"  deleted {name}")
            else:
                print(f"No collections found matching prefix '{prefix_literal}'.")

        if wc.users.db.get(user_id=user) is not None:
            wc.users.db.delete(user_id=user)
            print(f"Deleted user '{user}'")
        else:
            print(f"User '{user}' not found (already removed?)")

        if wc.roles.exists(role):
            wc.roles.delete(role_name=role)
            print(f"Deleted role '{role}'")
        else:
            print(f"Role '{role}' not found (already removed?)")

    finally:
        wc.close()

    print("\nDone. Client access revoked.")
    if not args.delete_data:
        print(
            f"Note: collections under '{prefix_literal}' were left in place. "
            "Re-run with --delete-data to remove them, or re-provision the client "
            "later to regain access to the same data."
        )


if __name__ == "__main__":
    main()
