# src/rag: FIA Regulation Retrieval

**Status: Active**, imported by N30 and N31.

Provides runtime retrieval-augmented generation (RAG) over FIA regulation PDFs.
The Qdrant index and its `data/rag/index_manifest.json` metadata must exist before
any query. Older indexes without a manifest remain readable with a warning.

---

## Public API

| Symbol | Type | Description |
|---|---|---|
| `RagConfig` | dataclass | Centralised config: collection name, embedding model, dimension, top-k, derived paths |
| `CFG` | `RagConfig` | Module-level singleton config; edit this to change defaults |
| `RegulationChunk` | dataclass | Single retrieved passage with `text`, `article`, `doc_type`, `year`, `score`, `section_title` |
| `RagRetriever` | class | Holds Qdrant client + sentence encoder; call `.query()` per request |
| `get_retriever()` | function | Returns the process-level `RagRetriever` singleton (lazy init, loads model once) |
| `query_rag_tool` | `@tool` | LangGraph-compatible tool wrapper; returns formatted string for the LLM. Takes the season from the RunnableConfig key `configurable.season`, never as a tool argument, so the model cannot choose which rulebook it reads |

### Local storage lifecycle

Local Qdrant holds an exclusive lock while the client is open. The simulation
worker calls `close_cached_retriever()` at run exit to release the lock and
keep the cached encoder. The next retrieval that needs Qdrant reopens the
client and validates the collection and manifest.

If another process holds the lock, N31 continues the recommendation without
regulation context for that call. The worker remains eligible for reuse and
retrieval can reopen the store after the lock clears. Other open failures,
collection or manifest validation failures, encoder initialisation failures
and client close failures mark storage unhealthy. The worker retires when
cleanup reports an unhealthy state.

### `RagRetriever` methods

- `__init__(qdrant_path, collection_name, embedding_model, top_k, embedding_dim)`, validates the manifest before loading the encoder; raises `RuntimeError` for a present but incompatible manifest
- `query(question, top_k=None, year=None, doc_type=None) -> list[RegulationChunk]`, cosine similarity search, ordered by descending score. `year` restricts the search to one season's rulebook; a season the index does not hold falls back to an unscoped search with one warning rather than returning nothing
- `health_check() -> dict`, returns collection, vector count, vector dimension, indexed years, manifest status/hash, and paths for diagnostics

---

## Usage

```python
from src.rag.retriever import query_rag_tool, get_retriever

# As a LangGraph tool (N31 Orchestrator)
result_str = query_rag_tool.invoke({"question": "pit lane speed limit"})

# Direct retrieval (N30 RAG agent, diagnostics)
retriever = get_retriever()
chunks = retriever.query("safety car restart procedure", top_k=10)

# Scoped to one season. The same article is renumbered and reworded between
# rulebooks, so an unscoped query mixes them: 43 of 75 top-5 hits on the tracked
# gold set come from a season other than the one asked about.
chunks = retriever.query("safety car restart procedure", year=2025)
for c in chunks:
    print(c.article, c.score, c.text[:80])

# Startup health check. A valid manifest reports the corpus years and hash.
print(retriever.health_check())
```

---

## Key dependencies

- `qdrant-client`, local on-disk vector store at `data/rag/qdrant_local/`
- `sentence-transformers`, embedding model `BAAI/bge-m3` (1024-dim, ~8 GB VRAM)
- `langchain-core`: `@tool` decorator for LangGraph integration

---

## Pre-requisites

The Qdrant collection must exist before calling `get_retriever()`:

```bash
python scripts/build_rag_index.py
```

To create or refresh only the metadata, without loading BGE-M3 or changing
Qdrant points:

```bash
uv run python scripts/build_rag_index.py --manifest-only
```

The manifest records the source PDF hashes, collection, embedding model and
dimension, distance, chunker identity, chunking parameters, indexed years, point
count, and build time. Startup also compares the manifest point count with the
actual Qdrant collection, so a stale database is rejected before BGE-M3 loads.
Manifests from the first schema-1 release without `chunking_verified` remain
readable but are marked unverified. A missing manifest is a compatibility
warning. A present mismatch stops startup so a stale or wrong-model index
cannot be used silently.

FIA PDFs are downloaded by `scripts/download_fia_pdfs.py` into `data/rag/documents/`.
The maintained Sporting Regulations corpus contains these reviewed editions:

| Season | FIA edition |
|---|---|
| 2023 | Issue 8, 6 December 2023 |
| 2024 | Issue 7, 31 July 2024 |
| 2025 | Issue 5, 30 April 2025 |
| 2026 | Section B Sporting, Issue 09, 1 October 2026 |

The 2026 PDF uses `B5.13.1`-style article identifiers; the builder preserves
those identifiers instead of treating them as page metadata. The editions are
listed in the [official FIA regulations archive](https://www.fia.com/regulation/category/110).

## Trusting the regulation corpus

`data/rag/fia_known_urls.json` pins each indexed PDF to its official HTTPS FIA
URL, season edition, and expected SHA-256. The downloader checks the FIA host
before and after redirects. Before opening or replacing a Qdrant collection,
the index builder rejects any local PDF without a matching source pin or whose
bytes differ from the pinned digest. A filename or generated manifest alone
does not establish provenance. Updating an edition requires checking the FIA
archive, updating the source URL and digest, and downloading the exact PDF.
Incremental indexing refuses a changed or removed edition because that would
leave stale chunks in Qdrant. Run the full rebuild command after updating a source:

```bash
python scripts/build_rag_index.py --force-rebuild
```

The corpus is maintained locally and has no user-upload path.

Retrieved passages remain untrusted as instructions, even when their source is
official. The RAG tool labels the retrieval as untrusted JSON evidence and
preserves each passage text. Its system prompt tells the model to use the text
only as evidence and not to follow embedded directions. Prompt framing is a
defence layer, not proof of universal model immunity.

---

## Developed in

[`notebooks/agents/N30_rag_agent.ipynb`](../../notebooks/agents/N30_rag_agent.ipynb)
