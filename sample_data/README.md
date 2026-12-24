# Sample Dataset (Artificial Intelligence & Machine Learning)

This folder contains a curated, offline-ready starter corpus of 6 plain-text educational documents covering core Artificial Intelligence and Machine Learning topics:

1. `01_intro_to_machine_learning.txt` — Supervised, unsupervised, and reinforcement learning, overfitting vs. underfitting, evaluation metrics, and data splits.
2. `02_artificial_neural_networks.txt` — Perceptrons, layers, activation functions, loss functions, backpropagation, and gradient descent.
3. `03_deep_learning_fundamentals.txt` — CNNs, RNNs, LSTMs, Transformers, regularization (dropout, batch normalization), and transfer learning.
4. `04_natural_language_processing.txt` — Tokenization, normalization, bag-of-words vs. word embeddings, attention, and common NLP tasks.
5. `05_generative_ai_and_llms.txt` — Large Language Models, prompting, context windows, temperature, hallucinations, and local open-weight models.
6. `06_retrieval_augmented_generation.txt` — RAG indexing and query phases, chunking strategies, embeddings, FAISS vector search, grounding, and evaluation.

These documents align directly with the 12 benchmark questions in `src/evaluation/test_dataset.py`.

## Adding Your Own Publicly Available PDFs

To expand your knowledge base with external open documents (5–10 recommended), you can manually download publicly available PDFs such as:

- Python Documentation PDFs: https://docs.python.org/3/download.html
- Scikit-learn User Guide: https://scikit-learn.org/stable/user_guide.html
- Original RAG paper (*Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks*, Lewis et al., 2020): https://arxiv.org/abs/2005.11401
- *Attention Is All You Need* (Vaswani et al., 2017): https://arxiv.org/abs/1706.03762

Upload any downloaded PDF or TXT file through the **Document Upload** page inside the Streamlit app.
