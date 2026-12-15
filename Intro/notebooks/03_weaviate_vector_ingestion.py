# 03_weaviate_vector_ingestion.py
# Vector ingestion (embeddings via Ollama) + vector / hybrid search demo.
#
# Prerequisites:
#   ollama pull nomic-embed-text
#
# What this script covers:
#   - Ingesting documents WITH embeddings (same rich schema as 02_)
#   - near_vector (pure semantic) search
#   - near_vector + filters
#   - hybrid search (BM25 + vector, RELATIVE_SCORE fusion)
#   - Understanding distance / certainty / score metadata

import weaviate
import weaviate.classes as wvc
from weaviate.classes.query import Filter
from weaviate.classes.config import Property, DataType
from weaviate.collections.classes.grpc import HybridFusion
from uuid import uuid4

from sample_documents import SAMPLE_DOCUMENTS
from utils import (
    get_embedding,
    get_embeddings_batch,
    parse_date,
    print_separator,
    print_object,
)

# --------------------------------------
# Config
# --------------------------------------
HOST        = "localhost"
PORT        = 8080
GRPC_PORT   = 50051
COLLECTION  = "KnowledgeBaseVec"   # separate collection so both scripts can coexist


# --------------------------------------
# 1. Connect
# --------------------------------------
print_separator("1. Connect")
client = weaviate.connect_to_local(host=HOST, port=PORT, grpc_port=GRPC_PORT)
print(f"Weaviate ready: {client.is_ready()}")


# --------------------------------------
# 2. (Re)create collection — no built-in vectorizer
#    We supply vectors manually from Ollama, so vectorizer=none.
# --------------------------------------
print_separator("2. Create collection (manual vectors)")

if client.collections.exists(COLLECTION):
    client.collections.delete(COLLECTION)
    print(f"  Dropped existing '{COLLECTION}'")

client.collections.create(
    name=COLLECTION,
    vectorizer_config=wvc.config.Configure.Vectorizer.none(),
    vector_index_config=wvc.config.Configure.VectorIndex.hnsw(
        distance_metric=wvc.config.VectorDistances.COSINE,
    ),
    inverted_index_config=wvc.config.Configure.inverted_index(
        index_null_state=True,
        index_property_length=True
        # bm25_b=0.75,
        # bm25_k1=1.2,
    ),
    properties=[
        Property(name="content",      data_type=DataType.TEXT),
        Property(name="genre",        data_type=DataType.TEXT),
        Property(
            name="tags",
            data_type=DataType.TEXT_ARRAY,
            tokenization=wvc.config.Tokenization.FIELD,
        ),
        Property(name="year",         data_type=DataType.INT),
        Property(name="rating",       data_type=DataType.NUMBER),
        Property(name="is_featured",  data_type=DataType.BOOL),
        Property(name="published_at", data_type=DataType.DATE),
    ],
)
print(f"  Collection '{COLLECTION}' created.")


# --------------------------------------
# 3. Generate embeddings for all documents
# --------------------------------------
print_separator("3. Generate embeddings via Ollama")

texts = [doc["content"] for doc in SAMPLE_DOCUMENTS]
embeddings = get_embeddings_batch(texts)
print(f"  Generated {len(embeddings)} embeddings, dim={len(embeddings[0])}")


# --------------------------------------
# 4. Ingest documents WITH vectors
# --------------------------------------
print_separator("4. Ingest documents (with vectors)")

with client.batch.dynamic() as batch:
    for doc, vector in zip(SAMPLE_DOCUMENTS, embeddings):
        batch.add_object(
            collection=COLLECTION,
            uuid=str(uuid4()),
            properties={
                "content":      doc["content"],
                "genre":        doc["genre"],
                "tags":         doc["tags"],
                "year":         doc["year"],
                "rating":       doc["rating"],
                "is_featured":  doc["is_featured"],
                "published_at": parse_date(doc["published_at"]),
            },
            vector=vector,   # ← the embedding we generated above
        )

col = client.collections.get(COLLECTION)
count = col.aggregate.over_all(total_count=True).total_count
print(f"  Ingested {count} objects with vectors.")


# --------------------------------------
# 5. Vector (near_vector) search
# --------------------------------------
# near_vector finds objects whose stored vector is closest to the query vector.
# Distance (cosine): 0 = identical, 2 = opposite.
# Certainty:         1 = identical, 0 = opposite  (= 1 - distance/2 for cosine).
print_separator("5. Vector (near_vector) search: 'smartphone with good camera'")

query_vec = get_embedding("smartphone with good camera")

results = col.query.near_vector(
    near_vector=query_vec,
    limit=3,
    return_metadata=["distance", "certainty"],
)

for obj in results.objects:
    print(f"  Content   : {obj.properties['content']}")
    print(f"  Genre     : {obj.properties['genre']}")
    print(f"  Distance  : {obj.metadata.distance:.4f}   (lower = more similar)")
    print(f"  Certainty : {obj.metadata.certainty:.4f}  (higher = more similar)")
    print_separator()


# --------------------------------------
# 6. Vector (near_vector) + filter (numeric)
# --------------------------------------
print_separator("6. Vector (near_vector) + filter: rating > 4.5")

results = col.query.near_vector(
    near_vector=get_embedding("art and paintings"),
    filters=Filter.by_property("rating").greater_than(4.5),
    limit=3,
    return_metadata=["distance", "certainty"],
)

for obj in results.objects:
    print(f"  Content  : {obj.properties['content']}")
    print(f"  Rating   : {obj.properties['rating']}")
    print(f"  Distance : {obj.metadata.distance:.4f}")
    print_separator()


# --------------------------------------
# 7. Vector (near_vector) + filter (boolean + list)
# --------------------------------------
print_separator("7. Vector (near_vector) + filter: is_featured=True AND tags contains 'health'")

results = col.query.near_vector(
    near_vector=get_embedding("healthy lifestyle"),
    filters=(
        Filter.by_property("is_featured").equal(True) &
        Filter.by_property("tags").contains_any(["health"])
    ),
    limit=5,
    return_metadata=["distance"],
)

for obj in results.objects:
    print(f"  Content     : {obj.properties['content']}")
    print(f"  is_featured : {obj.properties['is_featured']}")
    print(f"  Tags        : {obj.properties['tags']}")
    print(f"  Distance    : {obj.metadata.distance:.4f}")
    print_separator()


# --------------------------------------
# 8. Hybrid search  (BM25 + vector)
# --------------------------------------
# Hybrid combines keyword (BM25) and semantic (vector) scores.
# RELATIVE_SCORE fusion normalises both scores to [0,1] then averages them.
# The final `score` is the fused score (higher = more relevant).
print_separator("8. Hybrid search: 'climate and environment threats'")

query = "climate and environment threats"

results = col.query.hybrid(
    query=query,
    vector=get_embedding(query),
    fusion_type=HybridFusion.RELATIVE_SCORE,
    # alpha=0.5,      # 0 = pure BM25, 1 = pure vector, 0.5 = balanced. Default is 0.7
    limit=3,
    return_metadata=["score"],
)

for obj in results.objects:
    print(f"  Content : {obj.properties['content']}")
    print(f"  Genre   : {obj.properties['genre']}")
    print(f"  Score   : {obj.metadata.score:.4f}  (fused BM25+vector)")
    print_separator()


# --------------------------------------
# 9. Hybrid + filter (date range)
# --------------------------------------
print_separator("9. Hybrid + filter: published after 2023-01-01")

query = "startup funding challenges"

results = col.query.hybrid(
    query=query,
    vector=get_embedding(query),
    fusion_type=HybridFusion.RELATIVE_SCORE,
    alpha=0.5,
    filters=Filter.by_property("published_at").greater_than(parse_date("2023-01-01")),
    limit=5,
    return_metadata=["score"],
)

print(f"  Found {len(results.objects)} result(s)")
for obj in results.objects:
    print(f"  Content      : {obj.properties['content']}")
    print(f"  published_at : {obj.properties['published_at']}")
    print(f"  Score        : {obj.metadata.score:.4f}")
    print_separator()


# --------------------------------------
# Close
# --------------------------------------
client.close()
print("\nDone.")