"""
Shared helpers for infra scripts: connecting as root/admin, and the
naming convention that enforces isolation between clients.

Naming convention (enforced by convention + validated here, NOT by Weaviate
itself — Weaviate just matches whatever regex/prefix you give it):

    Collection prefix for client "<client>"  ->  "<client>_"
    Role name for client "<client>"          ->  "client_<client>"
    User id for client "<client>"            ->  "svc_<client>"

Keeping this in one place means infra never hand-rolls a prefix that could
collide with or shadow another client's prefix.
"""

import os
import re
import sys

import weaviate
from weaviate.classes.init import Auth
from weaviate.util import _capitalize_first_letter
from dotenv import load_dotenv

load_dotenv()

CLIENT_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,30}$")


def validate_client_name(client: str) -> str:
    """
    Enforce a safe, predictable client identifier: lowercase, starts with a
    letter, alphanumeric/underscore only. This is what becomes the collection
    prefix, so keep it strict -- a bad name here is a security boundary bug,
    not just a cosmetic one.
    """
    if not CLIENT_NAME_RE.match(client):
        sys.exit(
            f"Invalid client name '{client}'. Must match {CLIENT_NAME_RE.pattern} "
            "(lowercase letters, numbers, underscores, starting with a letter)."
        )
    return client


def collection_prefix(client: str) -> str:
    """The collection-name prefix pattern this client is scoped to, e.g. 'acme_*'."""
    return f"{client}_*"


def collection_name_prefix_literal(client: str) -> str:
    """
    The literal, Weaviate-stored-case prefix to match against real collection
    names (e.g. when filtering client.collections.list_all() yourself).

    IMPORTANT: Weaviate always capitalizes the first letter of every
    collection name server-side, no matter what case you create it with
    (e.g. a collection created as "acme_orders" is actually stored, and
    returned by list_all(), as "Acme_orders"). The weaviate-client RBAC
    permission builders apply this same capitalization automatically to the
    collection-name filter you pass to Permissions.collections(...) /
    Permissions.data(...) / Permissions.tenants(...), so RBAC itself stays
    correct without you doing anything -- but any code in THIS project that
    does its own manual string matching against collection names (e.g.
    `name.startswith(...)` for bulk deletion in deprovision_client.py) must
    use this capitalized form, or the match will silently never succeed.
    """
    return _capitalize_first_letter(f"{client}_")


def role_name(client: str) -> str:
    return f"client_{client}"


def user_id(client: str) -> str:
    return f"svc_{client}"


def connect_as_root() -> weaviate.WeaviateClient:
    """
    Connect as the root/admin user. Used ONLY by infra scripts.
    Requires ROOT_API_KEY and WEAVIATE_URL in the environment (.env).
    """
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
