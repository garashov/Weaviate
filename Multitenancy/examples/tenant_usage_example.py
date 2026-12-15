"""
CLIENT TEAM REFERENCE EXAMPLE -- shared-collection/tenant model.

Use this style only for a collection infra told you is shared (e.g.
"Documents"), where you were onboarded via infra/provision_tenant.py rather
than infra/provision_client.py. You do NOT create collections in this model;
you were given a tenant name to always pass on every call.

Set:
    WEAVIATE_URL
    WEAVIATE_CLIENT_API_KEY
    TENANT_NAME        e.g. "acme" (given to you by infra at onboarding)

Run: put WEAVIATE_URL, WEAVIATE_CLIENT_API_KEY and TENANT_NAME in a .env file
in this folder, or set them as shell environment variables, then:
    poetry run python examples/tenant_usage_example.py
"""

import os

import weaviate
from weaviate.classes.init import Auth
from dotenv import load_dotenv

load_dotenv()  # picks up a .env file in the current directory, if present


def connect():
    url = os.environ["WEAVIATE_URL"]
    api_key = os.environ["WEAVIATE_CLIENT_API_KEY"]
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


def main():
    tenant = os.environ.get("TENANT_NAME")
    if not tenant:
        raise SystemExit("Set TENANT_NAME -- the tenant id infra assigned you.")

    client = connect()
    try:
        # .with_tenant(...) scopes EVERY call below to your tenant only.
        # Omitting it, or passing a different tenant name, is rejected by
        # Weaviate's RBAC -- you simply cannot see another tenant's data.
        docs = client.collections.get("Documents").with_tenant(tenant)

        uuid = docs.data.insert({"title": "Welcome", "content": "First doc for this tenant."})
        print(f"Inserted {uuid} into tenant '{tenant}'")

        results = docs.query.fetch_objects(limit=5)
        print(f"Tenant '{tenant}' has {len(results.objects)} object(s) visible to it.")

    finally:
        client.close()


if __name__ == "__main__":
    main()
