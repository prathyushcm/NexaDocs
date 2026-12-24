# End-to-End RAG Workflow

This document traces the complete data flow from document upload to grounded answer generation.

## Mermaid Flowchart

```mermaid
flowchart TD
    A["Document Upload (PDF / TXT)"] --> B["Validate Type, Size & Non-Empty + SHA-256 Dedupe"]
    B --> C["Text Extraction (pypdf / TXT Loader)"]
    C --> D["Text Cleaning (NFKC, Hyphens, Whitespace)"]
    D --> E["Chunking (RecursiveCharacterTextSplitter\nSize=650, Overlap=120, Metadata Kept)"]
    E --> F["Embedding Generation (all-MiniLM-L6-v2, L2-Normalized)"]
    F --> G[("FAISS IndexFlatIP + chunks.json")]

    H["User Question"] --> I["Question Embedding (all-MiniLM-L6-v2)"]
    I --> J["Similarity Search (FAISS Top-K Cosine)"]
    G --> J
    J --> K["Relevant Chunks with Source & Page Metadata"]
    K --> L["Strict Grounded Prompt Assembly"]
    L --> M["Ollama Local LLM (llama3.2:3b)"]
    M --> N["Answer with Source Citations & Expandable Context"]
```

## Phase 1: Offline Document Indexing

1. **Upload & Validation**: Users upload one or more `.pdf` or `.txt` files. `validate_uploaded_file()` verifies extension, size limit, and non-emptiness.
2. **Duplicate Detection**: `compute_sha256()` checks `document_registry.json` so identical documents are not re-indexed redundantly.
3. **Text Extraction**: Each PDF page becomes a `LoadedDocument` carrying `document_name`, `page_number`, `total_pages`, and `doc_id`. TXT files load with encoding fallback.
4. **Text Cleaning**: Invisible characters, broken PDF hyphenations, and excess whitespace are cleaned while keeping paragraph breaks.
5. **Overlapping Chunking**: `RecursiveCharacterTextSplitter` breaks text along semantic boundaries (`\n\n`, `\n`, `. `, `? `, `! `, etc.) into chunks of `chunk_size` characters with `chunk_overlap` overlap.
6. **Embedding Generation**: `all-MiniLM-L6-v2` encodes each chunk into a 384-dimensional unit-normalized `float32` vector.
7. **Local Persistence**: Vectors are inserted into `FAISS IndexFlatIP` and written to `vector_db/index.faiss`; matching metadata is written to `vector_db/chunks.json`.

## Phase 2: Online Question Answering

1. **Question Input**: The user submits a question in the Streamlit Chat Workspace.
2. **Query Embedding**: The exact same `all-MiniLM-L6-v2` model embeds the question into a 384-dim unit vector.
3. **Vector Search**: FAISS computes exact cosine similarity against all indexed chunk vectors and returns the top-K highest-scoring chunks.
4. **Prompt Construction**: Retrieved chunks are formatted with `[Source N: filename, Page X | Chunk ID | Similarity]` headers and combined with the strict system prompt.
5. **Local Generation**: Ollama (`llama3.2:3b`) generates a grounded answer on `localhost:11434`. If Ollama is offline, the app catches `OllamaError` gracefully and still displays the retrieved context chunks.
6. **Display & Attribution**: The chat UI renders the answer, deduplicated source badges, and an expandable context inspector showing every retrieved chunk.

## Document Deletion Flow

When a user clicks **Remove** on a document in the Knowledge Base:
1. `FAISSVectorStore.remove_by_doc_id()` keeps only vectors belonging to other documents, reconstructs them, builds a fresh `IndexFlatIP`, and saves `index.faiss` and `chunks.json`.
2. The raw file in `data/documents/` is removed from disk.
3. The document record is deleted from `data/processed/document_registry.json`.
4. Subsequent searches immediately exclude the deleted document.
