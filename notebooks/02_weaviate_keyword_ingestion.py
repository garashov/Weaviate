# 02_weaviate_keyword_ingestion.py
# Non-vector (keyword / BM25) ingestion + keyword search demo.
#
# What this script covers:
#   - Creating a rich schema (TEXT, TEXT[], INT, NUMBER, BOOL, DATE)
#   - Ingesting documents WITHOUT embeddings  (no vectorizer needed)
#   - BM25 keyword search
#   - BM25 search with property filters
#   - Understanding BM25 metadata: score, explain_score

import weaviate
import weaviate.classes as wvc
from weaviate.classes.config import Property, DataType
from weaviate.classes.query import Filter
from uuid import uuid4

from sample_documents import SAMPLE_DOCUMENTS
from utils import (
    parse_date,
    print_separator,
    print_object
)

# --------------------------------------
# Config
# --------------------------------------
HOST        = "localhost"
PORT        = 8080
GRPC_PORT   = 50051
COLLECTION  = "KnowledgeBase"


# --------------------------------------
# 1. Connect
# --------------------------------------
print_separator("1. Connect")
client = weaviate.connect_to_local(host=HOST, port=PORT, grpc_port=GRPC_PORT)
print(f"Weaviate ready: {client.is_ready()}")


# --------------------------------------
# 2. (Re)create collection — no vectorizer
# --------------------------------------
print_separator("2. Create collection (keyword-only)")

if client.collections.exists(COLLECTION):
    client.collections.delete(COLLECTION)
    print(f"  Dropped existing '{COLLECTION}'")

client.collections.create(
    name=COLLECTION,
    # No vectorizer — objects are stored without embeddings
    vectorizer_config=wvc.config.Configure.Vectorizer.none(),
    # We still create an HNSW index (harmless without vectors; needed if you
    # later switch to hybrid ingestion on the same collection).
    vector_index_config=wvc.config.Configure.VectorIndex.hnsw(   # hnsw, flat, dynamic,
        distance_metric=wvc.config.VectorDistances.COSINE,
    ),
    inverted_index_config=wvc.config.Configure.inverted_index(
        index_null_state=True,                  # track whether a property is null (missing) or not. You can filter based on whether a field exists or is null.
        index_property_length=True,             # This makes Weaviate store the length of each property value
        # # BM25 tuning (optional but good to know about)
        # bm25_b=0.75,    # length normalisation (0 = off, 1 = full)
        # bm25_k1=1.2,    # term-frequency saturation (higher = more linear)
    ),
    properties=[
        # ── text fields ──────────────────────────────────────────────────────
        Property(name="content",      data_type=DataType.TEXT),
        Property(name="genre",        data_type=DataType.TEXT),
        # ── list of strings ──────────────────────────────────────────────────
        # tokenization=FIELD means the whole array entry is one token,
        # so Filter.by_property("tags").contains_any(["apple"]) works correctly.
        Property(
            name="tags",
            data_type=DataType.TEXT_ARRAY,
            tokenization=wvc.config.Tokenization.FIELD,
        ),
        # ── numeric ──────────────────────────────────────────────────────────
        Property(name="year",         data_type=DataType.INT),
        Property(name="rating",       data_type=DataType.NUMBER),   # float
        # ── boolean ──────────────────────────────────────────────────────────
        Property(name="is_featured",  data_type=DataType.BOOL),
        # ── date ─────────────────────────────────────────────────────────────
        Property(name="published_at", data_type=DataType.DATE),
    ],
)
print(f"  Collection '{COLLECTION}' created (no vectorizer).")


# --------------------------------------
# 3. Ingest documents (no vectors)
# --------------------------------------
print_separator("3. Ingest documents (no vectors)")

with client.batch.dynamic() as batch:
    for doc in SAMPLE_DOCUMENTS:
        batch.add_object(
            collection=COLLECTION,
            uuid=str(uuid4()),
            properties={
                "content":      doc["content"],
                "genre":        doc["genre"],
                "tags":         doc["tags"],          # list[str]
                "year":         doc["year"],           # int
                "rating":       doc["rating"],         # float
                "is_featured":  doc["is_featured"],    # bool
                "published_at": parse_date(doc["published_at"]),  # datetime
            },
            # NOTE: no vector= argument  →  stored without embedding
        )

col = client.collections.get(COLLECTION)
count = col.aggregate.over_all(total_count=True).total_count
print(f"  Ingested {count} objects (no vectors).")


# --------------------------------------
# 4. BM25 keyword search — basic
# --------------------------------------
print_separator("4. BM25: query = 'iPhone camera features'")

results = col.query.bm25(
    query="iPhone camera features",
    limit=3,
    return_metadata=["score", "explain_score"],
)

for obj in results.objects:
    print(f"  Content : {obj.properties['content']}")
    print(f"  Genre   : {obj.properties['genre']}")
    print(f"  Score   : {obj.metadata.score:.4f}")
    # explain_score shows which tokens matched and how much they contributed
    print(f"  Explain : {obj.metadata.explain_score}")
    print_separator()


# --------------------------------------
# 5. BM25 — restrict which properties are searched
# --------------------------------------
print_separator("5. BM25 on specific properties: query = 'symphony'")

results = col.query.bm25(
    query="symphony",
    query_properties=["content", "tags"],
    limit=3,
    return_metadata=["score"],
)

for obj in results.objects:
    print(f"  Content : {obj.properties['content']}")
    print(f"  Tags    : {obj.properties['tags']}")
    print(f"  Score   : {obj.metadata.score:.4f}")
    print_separator()


# --------------------------------------
# 6. BM25 + Filter (genre)
# --------------------------------------
print_separator("6. BM25 + filter: genre == 'science'")

results = col.query.bm25(
    query="space time universe",
    filters=Filter.by_property("genre").equal("science"),
    limit=5,
    return_metadata=["score"],
)

print(f"  Found {len(results.objects)} result(s)")
for obj in results.objects:
    print_object(obj)


# --------------------------------------
# 7. BM25 + Filter (boolean)
# --------------------------------------
print_separator("7. BM25 + filter: is_featured == True")

results = col.query.bm25(
    query="painting art history",
    filters=Filter.by_property("is_featured").equal(True),
    limit=5,
    return_metadata=["score"],
)

for obj in results.objects:
    print(f"  Content     : {obj.properties['content']}")
    print(f"  is_featured : {obj.properties['is_featured']}")
    print(f"  Score       : {obj.metadata.score:.4f}")
    print_separator()


# --------------------------------------
# 8. BM25 + Filter (numeric range)
# --------------------------------------
print_separator("8. BM25 + filter: rating >= 4.5 AND year >= 2023")

results = col.query.bm25(
    query="travel culture",
    filters=(
        Filter.by_property("rating").greater_or_equal(4.5) &
        Filter.by_property("year").greater_or_equal(2023)
    ),
    limit=5,
    return_metadata=["score"],
)

for obj in results.objects:
    print(f"  Content : {obj.properties['content']}")
    print(f"  Rating  : {obj.properties['rating']}   Year: {obj.properties['year']}")
    print(f"  Score   : {obj.metadata.score:.4f}")
    print_separator()


# --------------------------------------
# 9. BM25 + Filter (tags list — contains_any)
# --------------------------------------
print_separator("9. BM25 + filter: tags contains 'climate' OR 'ecology'")

results = col.query.bm25(
    query="planet threat",
    filters=Filter.by_property("tags").contains_any(["climate", "ecology"]),
    limit=5,
    return_metadata=["score"],
)

for obj in results.objects:
    print(f"  Content : {obj.properties['content']}")
    print(f"  Tags    : {obj.properties['tags']}")
    print(f"  Score   : {obj.metadata.score:.4f}")
    print_separator()


# --------------------------------------
# Close connection
# --------------------------------------
client.close()
print("Done.")