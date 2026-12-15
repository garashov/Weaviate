"""
CLIENT TEAM REFERENCE EXAMPLE -- prefix/namespace model.

This is what a client/project team runs with THEIR OWN credentials, once
infra has provisioned them (see infra/provision_client.sh). No further
infra/admin involvement is needed from this point on: this script's
`collections.create(...)` call below is exactly how the client creates any
new collection they need, whenever they need it.

Set these two environment variables (infra gives you both at onboarding):
    WEAVIATE_URL           e.g. http://weaviate.internal:8080
    WEAVIATE_CLIENT_API_KEY   the API key infra generated for you
    CLIENT_PREFIX          e.g. "acme_"  (must match what infra assigned you)

Run (either works -- pick whichever is easier):

  Option A: put the three values in a .env file in this folder
    WEAVIATE_URL=http://localhost:8080
    WEAVIATE_CLIENT_API_KEY=<your key>
    CLIENT_PREFIX=acme_
  then just run:
    poetry run python examples/client_usage_example.py

  Option B: set them as shell environment variables for this run
    PowerShell:
      $env:WEAVIATE_URL = "http://localhost:8080"
      $env:WEAVIATE_CLIENT_API_KEY = "<your key>"
      $env:CLIENT_PREFIX = "acme_"
      poetry run python examples/client_usage_example.py
    cmd.exe:
      set WEAVIATE_URL=http://localhost:8080
      set WEAVIATE_CLIENT_API_KEY=<your key>
      set CLIENT_PREFIX=acme_
      poetry run python examples/client_usage_example.py
    bash:
      export WEAVIATE_URL=http://localhost:8080
      export WEAVIATE_CLIENT_API_KEY=<your key>
      export CLIENT_PREFIX=acme_
      poetry run python examples/client_usage_example.py
"""

import os

import weaviate
from weaviate.classes.init import Auth
from weaviate.classes.config import Configure, Property, DataType
from weaviate.classes.query import MetadataQuery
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
    prefix = os.environ.get("CLIENT_PREFIX", "")
    if not prefix:
        raise SystemExit("Set CLIENT_PREFIX (e.g. 'acme_') -- this must match what infra assigned you.")

    collection_name = f"{prefix}support_tickets"

    client = connect()
    try:
        # --- Create a collection. Self-serve: no infra ticket needed, as long
        # --- as the name starts with your prefix. A name outside your prefix
        # --- (e.g. not starting with "acme_") will be REJECTED by Weaviate's
        # --- RBAC, the same way an out-of-schema CREATE TABLE would fail in Postgres.
        if client.collections.exists(collection_name):
            print(f"Collection '{collection_name}' already exists, reusing it.")
            tickets = client.collections.get(collection_name)
        else:
            tickets = client.collections.create(
                name=collection_name,
                properties=[
                    Property(name="subject", data_type=DataType.TEXT),
                    Property(name="body", data_type=DataType.TEXT),
                    Property(name="priority", data_type=DataType.TEXT),
                ],
                vector_config=Configure.Vectors.text2vec_transformers()
                if False
                else None,  # plug in your preferred vectorizer, or leave None for BM25-only
            )
            print(f"Created collection '{collection_name}'")

        # --- Insert data ---
        uuid = tickets.data.insert(
            {
                "subject": "Login issue",
                "body": "Cannot log in since this morning, getting a 500 error.",
                "priority": "high",
            }
        )
        print(f"Inserted object {uuid}")

        # --- Query data (BM25 keyword search here; swap for near_text/near_vector as needed) ---
        results = tickets.query.bm25(
            query="login error",
            limit=5,
            return_metadata=MetadataQuery(score=True),
        )
        print(f"Found {len(results.objects)} matching objects:")
        for obj in results.objects:
            print(f"  {obj.properties['subject']} (score={obj.metadata.score:.3f})")

        # --- Everything above only ever touches collections starting with
        # --- your prefix. Attempting to read/write a collection outside your
        # --- prefix (e.g. another client's) will raise a 403 from Weaviate.

    finally:
        client.close()


if __name__ == "__main__":
    main()
