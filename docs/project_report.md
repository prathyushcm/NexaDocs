# Project Report: Document Q&A Assistant Using Retrieval-Augmented Generation (RAG)

## 1. Introduction

Large Language Models (LLMs) excel at generating fluent natural language, yet their knowledge is frozen at pre-training time and excludes private, domain-specific, or newly uploaded documents. **NexaDocs** is an end-to-end, locally executed Retrieval-Augmented Generation (RAG) system that enables users to upload PDF and TXT documents and ask natural-language questions grounded strictly in their contents.

## 2. Problem Statement

Students, researchers, and engineers frequently work with large collections of PDFs, manuals, lecture notes, and policy documents. Manual keyword search fails when queries use synonyms or paraphrased concepts, while cloud-based AI assistants introduce subscription costs, data-privacy risks, and external API dependencies.

## 3. Objectives

1. Build a modular, open-source RAG pipeline in Python with zero paid APIs.
2. Support multi-file PDF and TXT upload with validation, deduplication, and error handling.
3. Preserve document metadata (filename, page number, chunk ID, source location) throughout ingestion and retrieval.
4. Perform fast local semantic search using `all-MiniLM-L6-v2` and **FAISS**.
5. Generate strictly grounded answers using a local **Ollama** LLM and cite exact sources.
6. Provide a polished **Streamlit** interface for chat, document management, evaluation, and configuration.
7. Validate pipeline behavior through automated tests and a 12-question evaluation suite.

## 4. Technology Stack

- **Backend & Core**: Python, `pandas`, `numpy`, `python-dotenv`, `requests`
- **Document Processing**: `pypdf` (with `PyPDF2` fallback), `langchain-text-splitters`
- **Embeddings**: `sentence-transformers` (`all-MiniLM-L6-v2`, 384 dimensions)
- **Vector Database**: `faiss-cpu` (`IndexFlatIP` with L2 normalization)
- **Local LLM**: Ollama (`llama3.2:3b` default, `mistral:7b` optional)
- **User Interface**: Streamlit
- **Testing**: `pytest`

## 5. Methodology

The project follows a clean two-phase RAG architecture:

1. **Offline Indexing**: Uploaded files are validated (extension, size, non-emptiness) and deduplicated via SHA-256 hashing. Text is extracted page-by-page (PDF) or with encoding fallback (TXT), cleaned to remove invisible characters and broken hyphenations, split into overlapping chunks, embedded into normalized 384-dim vectors, and stored persistently in `vector_db/index.faiss` alongside `vector_db/chunks.json`.
2. **Online Q&A**: User questions are embedded with the same model. FAISS retrieves the top-K most similar chunks by cosine similarity. Those chunks are inserted into a strict grounding prompt instructing the local Ollama model to answer *only* from the provided context and to abstain when evidence is absent. Answers are displayed alongside source badges and expandable context excerpts.

## 6. Chunking Strategy

The system uses LangChain's `RecursiveCharacterTextSplitter` with separator priority `["\n\n", "\n", ". ", "? ", "! ", "; ", ", ", " ", ""]`.

- **Default Chunk Size**: `650` characters (configurable `200–2000`), balancing fine-grained semantic focus with sufficient context per chunk.
- **Default Chunk Overlap**: `120` characters (configurable), preserving definitions and sentences that span chunk boundaries.

## 7. Embedding Model Selection

`all-MiniLM-L6-v2` (from `sentence-transformers`) was selected because it is:
- Compact (~90 MB) and fast on consumer CPUs.
- Trained specifically for semantic similarity and retrieval tasks.
- Produces 384-dimensional vectors that keep FAISS memory usage minimal.

## 8. Vector Database Selection

**FAISS** (`IndexFlatIP`) was selected over heavier client-server databases because it runs in-process with zero background daemon, persists cleanly to local disk (`index.faiss`), and computes exact cosine similarity when vectors are L2-normalized. For document deletion, `FAISSVectorStore.remove_by_doc_id()` reconstructs kept vectors and rebuilds the index immediately so removed documents never reappear in search results.

## 9. Local LLM Selection

System hardware inspection showed **16.5 GB RAM**, **6 physical / 12 logical CPU cores**, and CPU-only PyTorch. **Llama 3.2 (3B)** (`llama3.2:3b`) via Ollama was selected as the default local model because it fits comfortably in memory (~3–4 GB during inference) while remaining responsive on CPU. Users with dedicated GPUs or higher RAM can switch to `mistral:7b` directly in the **Settings** tab.

## 10. Results and Evaluation

The application includes:
- A modular `pytest` suite (`tests/`) verifying PDF/TXT extraction, empty/corrupt handling, text cleaning, chunk metadata preservation, embedding normalization, FAISS persistence and deletion, RAG orchestration, deduplication, evaluation scoring, and graceful Ollama-offline handling.
- A 12-question evaluation suite (`src/evaluation/test_dataset.py`) measuring retrieval hit rate, keyword coverage, token F1 overlap, source grounding, and out-of-scope refusal. See [evaluation_report.md](evaluation_report.md) for full details and instructions to record live Ollama scores locally.

## 11. Conclusion

NexaDocs demonstrates a complete, transparent, and privacy-preserving RAG architecture using 100% open-source local tooling. Every core requirement—multi-document ingestion, configurable chunking, local embeddings, persistent FAISS search with deletion, Ollama integration, source attribution, Streamlit UI, evaluation, testing, and documentation—is implemented cleanly and ready for demonstration and viva presentation.

## 12. Future Scope

- OCR integration for scanned, image-based PDFs.
- Hybrid retrieval combining BM25 keyword search with FAISS dense vectors.
- Token-by-token streaming responses in the Streamlit chat UI.
- Support for DOCX, Markdown, and structured CSV documents.
- Cross-encoder reranking and multi-turn conversational query rewriting.
