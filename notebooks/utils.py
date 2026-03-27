# utils.py
# General-purpose utilities (no Weaviate dependency)

import ollama
import numpy as np
from datetime import datetime, timezone


# --------------------------------------
# Embedding via Ollama
# --------------------------------------
OLLAMA_EMBED_MODEL = "mxbai-embed-large"   # pull with: ollama pull mxbai-embed-large

def get_embedding(text: str) -> list[float]:
    """Return a single embedding vector for a text string."""
    response = ollama.embeddings(model=OLLAMA_EMBED_MODEL, prompt=text)
    return response["embedding"]

def get_embeddings_batch(texts: list[str]) -> list[list[float]]:
    """Return embedding vectors for a list of texts."""
    return [get_embedding(t) for t in texts]


# --------------------------------------
# Date helpers
# --------------------------------------
def parse_date(date_str: str) -> datetime:
    """Parse a YYYY-MM-DD string into a UTC-aware datetime (required by Weaviate)."""
    return datetime.strptime(date_str, "%Y-%m-%d").replace(tzinfo=timezone.utc)


# --------------------------------------
# Pretty printing
# --------------------------------------
def print_separator(label: str = ""):
    width = 60
    if label:
        pad = (width - len(label) - 2) // 2
        print(f"\n{'─' * pad} {label} {'─' * pad}")
    else:
        print("─" * width)

def print_object(obj, show_vector: bool = False):
    """Pretty-print a single Weaviate result object."""
    print(f"  UUID    : {obj.uuid}")
    for k, v in obj.properties.items():
        print(f"  {k:<12}: {v}")
    if show_vector and obj.vector:
        vec = obj.vector.get("default", [])
        print(f"  vector  : [{vec[0]:.4f}, {vec[1]:.4f}, ... ] (dim={len(vec)})")
    if obj.metadata:
        m = obj.metadata
        if hasattr(m, "distance")  and m.distance  is not None: print(f"  distance : {m.distance:.4f}")
        if hasattr(m, "certainty") and m.certainty is not None: print(f"  certainty: {m.certainty:.4f}")
        if hasattr(m, "score")     and m.score     is not None: print(f"  score    : {m.score:.4f}")
    print_separator()

