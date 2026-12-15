"""
Infra audit script: list all multi-tenant collections and their tenants
(the shared-collection/tenant model -- see infra/provision_tenant.py),
along with which role/user is scoped to each tenant.

This is the tenant-model counterpart to infra/list_clients.py, which audits
the prefix/namespace model instead. Keep them separate: the two models have
different shapes (client -> collections under a prefix, vs. collection ->
tenants -> role/user), and merging them into one script would mean a
confusing combined view or a --mode flag that's really two scripts wearing
one filename.

Usage:
    poetry run python infra/list_tenants.py
"""

from common import connect_as_root


def main():
    wc = connect_as_root()
    try:
        # simple=False is required here: the default (simple=True) response
        # does NOT include multi_tenancy_config, so multi-tenant collections
        # would be invisible to this script without it.
        all_collections = wc.collections.list_all(simple=False)
        multi_tenant_collections = {
            name: cfg for name, cfg in all_collections.items() if cfg.multi_tenancy_config.enabled
        }

        if not multi_tenant_collections:
            print("No multi-tenant collections found yet.")
            print("Create one with: poetry run python examples/shared_collection_schema.py")
            return

        all_roles = wc.roles.list_all()
        # provision_tenant.py names tenant-scoped roles "tenant_<collection>_<tenant>"
        tenant_roles = {name: r for name, r in all_roles.items() if name.startswith("tenant_")}

        # Fetch each collection's tenants once, reuse for both the per-collection
        # printout below and the orphaned-role check at the end.
        tenants_by_collection = {
            coll_name: wc.collections.get(coll_name).tenants.get()
            for coll_name in multi_tenant_collections
        }

        for coll_name in sorted(multi_tenant_collections):
            tenants = tenants_by_collection[coll_name]
            print(f"\n{coll_name}")
            print("-" * len(coll_name))
            if not tenants:
                print("  (no tenants yet)")
                continue

            for tenant_name, tenant in sorted(tenants.items()):
                expected_role = f"tenant_{coll_name}_{tenant_name}"
                has_role = expected_role in tenant_roles
                role_note = expected_role if has_role else "(no matching role found)"
                print(f"  tenant '{tenant_name}'  status={tenant.activity_status.value:<10}  role={role_note}")

        # Flag any tenant-scoped role that doesn't correspond to a live tenant
        # (e.g. left over after a collection or tenant was deleted by hand).
        all_known_tenant_keys = {
            f"tenant_{coll_name}_{tenant_name}"
            for coll_name, tenants in tenants_by_collection.items()
            for tenant_name in tenants
        }
        orphaned_roles = [r for r in tenant_roles if r not in all_known_tenant_keys]
        if orphaned_roles:
            print(f"\nWarning: {len(orphaned_roles)} tenant-scoped role(s) with no matching tenant found:")
            for r in orphaned_roles:
                print(f"  - {r}")

        print(f"\nTotal multi-tenant collections: {len(multi_tenant_collections)}")

    finally:
        wc.close()


if __name__ == "__main__":
    main()
