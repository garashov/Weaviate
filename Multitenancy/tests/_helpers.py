"""
Shared helpers for tests/verify_*.py and examples/shared_collection_schema.py.

This is NOT an infra script -- infra/ is pure bash+curl now (see infra/*.sh).
This module exists only because the test suite and the one-time schema-setup
example need the SAME naming convention and permission-building logic that
the bash scripts implement, and duplicating that logic by hand in three test
files would risk them drifting out of sync with each other (and with what
the bash scripts actually enforce).

Keep this file's naming convention and permission shapes in lockstep with
infra/common.sh and infra/provision_client.sh / infra/provision_tenant.sh --
if you change a prefix/role/user naming rule or a permission action name in
the bash scripts, mirror it here too, or the tests will quietly test the
wrong thing.
"""

import os
import re
import sys

import weaviate
from weaviate.classes.init import Auth
from weaviate.classes.rbac import Permissions
from weaviate.util import _capitalize_first_letter
from dotenv import load_dotenv

load_dotenv()

# No underscores: "_" ends the prefix, so "acme" would also match "acme_eu".
# See infra/common.sh's validate_client_name() for the full explanation.
CLIENT_NAME_RE = re.compile(r"^[a-z][a-z0-9]{1,30}$")


def validate_client_name(client: str) -> str:
    if not CLIENT_NAME_RE.fullmatch(client):
        sys.exit(
            f"Invalid client name '{client}'. Must match {CLIENT_NAME_RE.pattern} "
            "(lowercase letters and numbers only, starting with a letter; no underscores)."
        )
    return client


def collection_prefix(client: str) -> str:
    return f"{client}_*"


def collection_name_prefix_literal(client: str) -> str:
    """See infra/common.sh's identically-named function for the full
    explanation of why this capitalization is needed."""
    return _capitalize_first_letter(f"{client}_")


def role_name(client: str) -> str:
    return f"client_{client}"


def user_id(client: str) -> str:
    return f"svc_{client}"


def tenant_role_name(collection: str, client: str) -> str:
    return f"tenant_{collection}_{client}"


def connect_as_root() -> weaviate.WeaviateClient:
    url = os.environ.get("WEAVIATE_URL", "http://localhost:8080")
    grpc = os.environ.get("WEAVIATE_GRPC_URL", "localhost:50051")
    root_key = os.environ.get("ROOT_API_KEY")
    if not root_key:
        sys.exit("ROOT_API_KEY not set. Copy .env.example to .env and fill it in.")

    host = url.replace("http://", "").replace("https://", "").split(":")[0]
    http_port = int(url.rsplit(":", 1)[-1]) if ":" in url.split("//")[-1] else 8080
    grpc_host, grpc_port = (grpc.split(":") + ["50051"])[:2]

    return weaviate.connect_to_custom(
        http_host=host,
        http_port=http_port,
        http_secure=url.startswith("https"),
        grpc_host=grpc_host,
        grpc_port=int(grpc_port),
        grpc_secure=False,
        auth_credentials=Auth.api_key(root_key),
    )


def build_client_permissions(prefix: str, access: str) -> list:
    """Prefix/namespace model -- matches infra/provision_client.sh's
    permission set exactly (same actions, same scoping)."""
    if access == "read-only":
        return [
            Permissions.collections(collection=prefix, read_config=True),
            Permissions.data(collection=prefix, read=True),
            Permissions.tenants(collection=prefix, read=True),
        ]
    return [
        Permissions.collections(
            collection=prefix,
            read_config=True,
            create_collection=True,
            update_config=True,
            delete_collection=True,
        ),
        Permissions.data(collection=prefix, create=True, read=True, update=True, delete=True),
        Permissions.tenants(collection=prefix, create=True, read=True, update=True, delete=True),
    ]


def build_tenant_permissions(collection: str, tenant: str, access: str) -> list:
    """Shared-collection/tenant model -- matches infra/provision_tenant.sh's
    permission set exactly."""
    if access == "read-only":
        return [Permissions.data(collection=collection, tenant=tenant, read=True)]
    return [
        Permissions.data(
            collection=collection, tenant=tenant, create=True, read=True, update=True, delete=True
        ),
    ]
