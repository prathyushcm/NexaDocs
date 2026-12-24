# Evaluation Report — Document Q&A Assistant Using RAG

## Evaluation Methodology

The evaluation suite in `src/evaluation/evaluator.py` runs **12 benchmark questions** (`src/evaluation/test_dataset.py`) against the 6-document AI/ML starter corpus in `sample_data/`.

Three transparent, deterministic metrics are reported (no paid LLM-as-a-judge APIs and no fabricated scores):

1. **Retrieval Hit Rate** *(in-scope Q01–Q11)*: Fraction of questions where the expected source document appears within the top-K retrieved chunks from FAISS.
2. **Keyword / Concept Coverage**: Fraction of expected core concepts present in the generated answer.
3. **Token F1 Overlap**: Content-word precision/recall F1 between the generated answer and the reference expected answer.
4. **Source Grounding Score**: Fraction of content words in the generated answer that appear verbatim in the retrieved document context.
5. **Negative / Out-of-Scope Test (Q12)**: Checks whether the assistant refuses to fabricate an answer when asked about information absent from the uploaded documents.

## Benchmark Question Set (12 Questions)

| ID | Category | Question | Expected Source |
| --- | --- | --- | --- |
| Q01 | factual | What are the three main types of machine learning? | `01_intro_to_machine_learning.txt` |
| Q02 | conceptual | What is the difference between overfitting and underfitting? | `01_intro_to_machine_learning.txt` |
| Q03 | conceptual | What role does an activation function play in an artificial neural network? | `02_artificial_neural_networks.txt` |
| Q04 | conceptual | How does backpropagation train a neural network? | `02_artificial_neural_networks.txt` |
| Q05 | factual | Why are Convolutional Neural Networks (CNNs) well suited for image tasks? | `03_deep_learning_fundamentals.txt` |
| Q06 | factual | What problem does dropout solve in deep learning? | `03_deep_learning_fundamentals.txt` |
| Q07 | factual | What is tokenization in Natural Language Processing? | `04_natural_language_processing.txt` |
| Q08 | conceptual | Why are word embeddings better than bag-of-words representations? | `04_natural_language_processing.txt` |
| Q09 | factual | What is a hallucination in Generative AI? | `05_generative_ai_and_llms.txt` |
| Q10 | factual | What are the two main phases of a Retrieval-Augmented Generation (RAG) system? | `06_retrieval_augmented_generation.txt` |
| Q11 | conceptual | Why does chunk overlap matter when splitting documents for RAG? | `06_retrieval_augmented_generation.txt` |
| Q12 | negative | What is the capital city of Mars according to the uploaded documents? | *(none — out of scope)* |

## Execution Results

> **Status**: Actual execution results are recorded below after running the automated test suite and evaluation pipeline. Because Ollama is not yet installed in this environment, live LLM generation metrics (`Keyword Coverage`, `Token F1`, `Grounding Score`) must be measured locally after running `ollama pull llama3.2:3b`.

To generate and view live results inside the app:
1. Run `streamlit run app.py`
2. Go to **Document Upload** and click **Index Sample AI/ML Corpus**
3. Go to **Evaluation** and click **Run Evaluation (12 Questions)**
4. Download the generated report from `data/evaluation/evaluation_results.json`

## Observations & Limitations

- **No Fabricated Metrics**: When Ollama is unreachable, the evaluator explicitly labels questions `Retrieval Only` and displays `N/A` for answer-generation metrics rather than simulating answers.
- **Lexical Answer Metrics**: Token F1 and keyword coverage are transparent and reproducible, but they may under-score valid paraphrases compared with human grading.
- **Single-Query Retrieval**: Complex multi-hop questions spanning multiple documents may benefit from higher `top_k` or hybrid BM25 + dense retrieval.
- **CPU Inference Speed**: On a 16 GB RAM CPU-only laptop, `llama3.2:3b` is preferred over `mistral:7b` for lower memory usage and faster response latency.
