# Weaviate Vector DB — Demo

Hands-on scripts that walk through Weaviate's core features: schema design, keyword search, vector search, and hybrid search.

## Stack

| Tool | Purpose |
|------|---------|
| Weaviate (Docker) | Vector database |
| Ollama (`mxbai-embed-large`) | Local embedding model |
| Python 3.10 + Poetry | Runtime & dependency management |

## Setup

```bash
# 1. Start Weaviate
docker compose up -d

# 2. Install dependencies
poetry install

# 3. Pull the embedding model (required for script 03)
ollama pull mxbai-embed-large
```

## Scripts

All scripts live in `notebooks/` and connect to `localhost:8080`.

| Script | What it covers |
|--------|---------------|
| `01_weaviate_general.py` | Connect, list collections, inspect schema, fetch & delete objects |
| `02_weaviate_keyword_ingestion.py` | Create a rich schema, ingest without vectors, BM25 keyword search + filters |
| `03_weaviate_vector_ingestion.py` | Ingest with Ollama embeddings, semantic (`near_vector`) search, hybrid search |
| `sample_documents.py` | Shared sample data (10 documents across genres) used by scripts 02 & 03 |
| `utils.py` | Helpers: Ollama embedding calls, date parsing, pretty-print utilities |

## Collections

| Collection | Vectorizer | Used in |
|-----------|-----------|---------|
| `KnowledgeBase` | none (BM25 only) | `02_` |
| `KnowledgeBaseVec` | manual via Ollama | `03_` |

Both share the same schema: `content`, `genre`, `tags`, `year`, `rating`, `is_featured`, `published_at`.
