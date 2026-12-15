# 01_weaviate_general.py
# General interaction with Weaviate:
#   - connect / check readiness
#   - list collections
#   - inspect a collection's schema
#   - fetch objects (with and without vectors)
#   - delete a single object
#   - delete a whole collection

import weaviate
import weaviate.classes as wvc
from weaviate.classes.query import Filter

from utils import print_separator, print_object

# --------------------------------------
# Config
# --------------------------------------
HOST          = "localhost"
PORT          = 8080
GRPC_PORT     = 50051
COLLECTION    = "KnowledgeBaseVec"


# --------------------------------------
# 1. Connect
# --------------------------------------
print_separator("1. Connect")
client = weaviate.connect_to_local(host=HOST, port=PORT, grpc_port=GRPC_PORT)
print(f"Weaviate ready: {client.is_ready()}")


# --------------------------------------
# 2. List all collections
# --------------------------------------
print_separator("2. List collections")
collections = client.collections.list_all()
for name, meta in collections.items():
    print(f"  - {name}")


# --------------------------------------
# 3. Inspect a collection's schema
# --------------------------------------
print_separator(f"3. Schema of '{COLLECTION}'")
if client.collections.exists(COLLECTION):
    col = client.collections.get(COLLECTION)
    config = col.config.get()

    print(f"  Name            : {config.name}")
    print(f"  Vectorizer      : {config.vectorizer}")
    print(f"  Distance metric : {config.vector_index_config.distance_metric}")
    print("\n  Properties:")
    for prop in config.properties:
        print(f"    {prop.name:<20} {prop.data_type}")
else:
    print(f"  Collection '{COLLECTION}' does not exist.")


# --------------------------------------
# 4. Count objects
# --------------------------------------
print_separator("4. Object count")
if client.collections.exists(COLLECTION):
    col = client.collections.get(COLLECTION)
    agg = col.aggregate.over_all(total_count=True)
    print(f"  Total objects in '{COLLECTION}': {agg.total_count}")


# --------------------------------------
# 5. Fetch first N objects (no vectors)
# --------------------------------------
print_separator("5. Fetch first 3 objects")
if client.collections.exists(COLLECTION):
    col = client.collections.get(COLLECTION)
    results = col.query.fetch_objects(limit=3)
    for obj in results.objects:
        print_object(obj)


# --------------------------------------
# 6. Fetch objects WITH vectors
# --------------------------------------
print_separator("6. Fetch 2 objects with their vectors")
if client.collections.exists(COLLECTION):
    col = client.collections.get(COLLECTION)
    results = col.query.fetch_objects(limit=2, include_vector=True)
    for obj in results.objects:
        print_object(obj, show_vector=True)


# --------------------------------------
# 7. Fetch a single object by UUID
# --------------------------------------
print_separator("7. Fetch object by UUID")
if client.collections.exists(COLLECTION):
    col = client.collections.get(COLLECTION)
    # grab the first UUID from a fetch, then re-fetch by id
    first_uuid = col.query.fetch_objects(limit=1).objects[0].uuid
    obj = col.query.fetch_object_by_id(first_uuid)
    if obj:
        print_object(obj)
    else:
        print(f"  No object found with UUID {first_uuid}")


# --------------------------------------
# 10. Delete a single object by UUID
# --------------------------------------
print_separator("10. Delete a single object by UUID")
if client.collections.exists(COLLECTION):
    col = client.collections.get(COLLECTION)
    target_uuid = col.query.fetch_objects(limit=1).objects[0].uuid
    col.data.delete_by_id(target_uuid)
    print(f"  Deleted object with UUID: {target_uuid}")

    # Confirm deletion
    obj = col.query.fetch_object_by_id(target_uuid)
    print(f"  Object still exists: {obj is not None}")


# # --------------------------------------
# # 11. Delete a whole collection  (commented out for safety)
# # --------------------------------------
# print_separator("11. Delete collection")
# if client.collections.exists(COLLECTION):
#     client.collections.delete(COLLECTION)
#     print(f"  Collection '{COLLECTION}' deleted.")
    
# # Confirm deletion
# if client.collections.exists(COLLECTION):
#     print(f"  Collection '{COLLECTION}' still exists.")


# --------------------------------------
# Close connection
# --------------------------------------
client.close()
print("\nDone.")