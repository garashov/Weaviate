"""
INFRA / SCHEMA-OWNER REFERENCE EXAMPLE -- one-time step for the tenant model.

Run this ONCE (as root/admin) to create a shared, multi-tenant-enabled
collection that several clients will use via infra/provision_tenant.py.

This is schema design, not a self-serve action -- it decides the shape of
data all tenants of this collection will share, so it stays with whoever
owns that service, not with each client team.

Usage:
    poetry run python examples/shared_collection_schema.py
"""

from weaviate.classes.config import Configure, Property, DataType

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tests"))
from _helpers import connect_as_root  # noqa: E402


def main():
    wc = connect_as_root()
    try:
        if wc.collections.exists("Documents"):
            print("Collection 'Documents' already exists.")
            return

        wc.collections.create(
            name="Documents",
            multi_tenancy_config=Configure.multi_tenancy(enabled=True),
            properties=[
                Property(name="title", data_type=DataType.TEXT),
                Property(name="content", data_type=DataType.TEXT),
            ],
        )
        print("Created multi-tenant collection 'Documents'.")
        print("Add clients to it with: poetry run python infra/provision_tenant.py --collection Documents --client <name>")
    finally:
        wc.close()


if __name__ == "__main__":
    main()
