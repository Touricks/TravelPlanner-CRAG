# Day 3: Hybrid Search Implementation Design
> Created: 2026-01-05
> Status: Pending Review

---

## 1. Overview

**Goal:** Create OceanBase Hybrid Search table and migrate 5925 POIs from PostgreSQL.

**Key Components:**
- `OceanbaseVectorStore` with `include_sparse=True` + `include_fulltext=True`
- DashScope Embeddings (text-embedding-v4, 1024-dim)
- TF-IDF Sparse Encoder (already implemented)

---

## 2. Current Status

| Item | Status |
|------|--------|
| PostgreSQL `places` table | 5925 records |
| `data/pois_export.json` | Exists (needs refresh) |
| `sparse_encoder.py` | Complete |
| `migrate_pg_to_oceanbase_hybrid.py` | Complete |
| OceanBase `pois` table | **NOT CREATED** |
| `connection.py` | Uses HuggingFace (384-dim) - needs update |
| `search.py` | Skeleton only - needs full implementation |

---

## 3. Implementation Plan

### Step 1: Refresh JSON Data from PostgreSQL (MCP)
```sql
SELECT id, name, city, state, latitude, longitude,
       rating, reviews_count, price_level, primary_category,
       editorial_summary
FROM places
```

### Step 2: Run Migration Script
```bash
cd CRAG-travelplanner
python scripts/migrate_pg_to_oceanbase_hybrid.py
```

**Creates table with:**
- Dense Vector: 1024-dim (DashScope text-embedding-v4)
- Sparse Vector: TF-IDF vocabulary-based
- Fulltext Index: For exact phrase matching

### Step 3: Update `connection.py`
- Replace HuggingFaceEmbeddings with DashScopeEmbeddings
- Update EMBEDDING_DIM from 384 to 1024
- Add Hybrid Store initialization with sparse+fulltext

### Step 4: Complete `search.py`
Implement full `hybrid_search()` using `advanced_hybrid_search()`:
```python
def hybrid_search(store, query, user_features, search_mode, top_k):
    sparse_query = tfidf_encoder.encode(query)
    weights = WEIGHT_PRESETS[search_mode]
    results = store.advanced_hybrid_search(
        vector_query=query,
        sparse_query=sparse_query,
        fulltext_query=query,
        modality_weights=weights,
        k=top_k
    )
    return convert_to_poi_results(results)
```

---

## 4. Search Mode Weights

| Mode | Vector | Sparse | Fulltext | Use Case |
|------|--------|--------|----------|----------|
| balanced | 40% | 30% | 30% | General queries |
| semantic | 70% | 20% | 10% | Conceptual search |
| keyword | 20% | 60% | 20% | Specific terms |
| exact | 10% | 20% | 70% | Exact phrases |

---

## 5. Files to Modify

1. `data/pois_export.json` - Refresh from PostgreSQL
2. `seekdb_agent/db/connection.py` - DashScopeEmbeddings + Hybrid Store
3. `seekdb_agent/db/search.py` - Full hybrid_search() implementation
4. `tests/test_hybrid_search.py` - New test file

---

## 6. Verification

```python
# Test hybrid search
from seekdb_agent.db.connection import get_hybrid_store
from seekdb_agent.db.search import hybrid_search

store = get_hybrid_store()
results = hybrid_search(
    store,
    query="family beach vacation",
    user_features={"destination": "Tampa"},
    search_mode="balanced"
)
assert len(results) > 0
```

---

## 7. Risk Mitigation

| Risk | Mitigation |
|------|------------|
| DashScope API rate limit | Batch size = 25, with delays |
| OceanBase connection error | Use errorlog solutions |
| Embedding dimension mismatch | Drop old table, recreate |

---

**Estimated Time:** 0.5 day (as per sprint plan)