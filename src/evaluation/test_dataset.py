"""Structured evaluation dataset (12 questions) grounded in the AI/ML sample corpus."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class EvaluationQuestion:
    """A single benchmark question for evaluating retrieval and grounded answers."""

    question_id: str
    question: str
    expected_answer: str
    expected_source: str
    key_terms: list[str] = field(default_factory=list)
    category: str = "factual"  # "factual" | "conceptual" | "negative"


DEFAULT_EVALUATION_QUESTIONS: list[EvaluationQuestion] = [
    EvaluationQuestion(
        question_id="Q01",
        question="What are the three main types of machine learning?",
        expected_answer=(
            "The three main types of machine learning are supervised learning, "
            "unsupervised learning, and reinforcement learning."
        ),
        expected_source="01_intro_to_machine_learning.txt",
        key_terms=["supervised", "unsupervised", "reinforcement"],
        category="factual",
    ),
    EvaluationQuestion(
        question_id="Q02",
        question="What is the difference between overfitting and underfitting?",
        expected_answer=(
            "Overfitting occurs when a model learns noise and performs well on training "
            "data but poorly on unseen data, while underfitting occurs when a model is "
            "too simple to capture underlying patterns and performs poorly on both."
        ),
        expected_source="01_intro_to_machine_learning.txt",
        key_terms=["overfitting", "underfitting", "training", "unseen"],
        category="conceptual",
    ),
    EvaluationQuestion(
        question_id="Q03",
        question="What role does an activation function play in an artificial neural network?",
        expected_answer=(
            "An activation function introduces non-linearity into a neuron's output so "
            "the network can learn complex patterns beyond linear relationships."
        ),
        expected_source="02_artificial_neural_networks.txt",
        key_terms=["non-linearity", "activation", "complex", "neuron"],
        category="conceptual",
    ),
    EvaluationQuestion(
        question_id="Q04",
        question="How does backpropagation train a neural network?",
        expected_answer=(
            "Backpropagation computes gradients of the loss function with respect to each "
            "weight using the chain rule and updates weights via gradient descent to reduce error."
        ),
        expected_source="02_artificial_neural_networks.txt",
        key_terms=["gradients", "chain rule", "loss", "weights"],
        category="conceptual",
    ),
    EvaluationQuestion(
        question_id="Q05",
        question="Why are Convolutional Neural Networks (CNNs) well suited for image tasks?",
        expected_answer=(
            "CNNs use convolutional filters and pooling layers to capture spatial hierarchies "
            "like edges, textures, and shapes while reducing parameter count through weight sharing."
        ),
        expected_source="03_deep_learning_fundamentals.txt",
        key_terms=["convolutional", "spatial", "pooling", "weight sharing"],
        category="factual",
    ),
    EvaluationQuestion(
        question_id="Q06",
        question="What problem does dropout solve in deep learning?",
        expected_answer=(
            "Dropout reduces overfitting by randomly deactivating a fraction of neurons "
            "during training so the network does not rely too heavily on specific neurons."
        ),
        expected_source="03_deep_learning_fundamentals.txt",
        key_terms=["overfitting", "randomly", "neurons", "training"],
        category="factual",
    ),
    EvaluationQuestion(
        question_id="Q07",
        question="What is tokenization in Natural Language Processing?",
        expected_answer=(
            "Tokenization is the process of splitting raw text into smaller units such as "
            "words, subwords, or characters called tokens for model processing."
        ),
        expected_source="04_natural_language_processing.txt",
        key_terms=["splitting", "words", "subwords", "tokens"],
        category="factual",
    ),
    EvaluationQuestion(
        question_id="Q08",
        question="Why are word embeddings better than bag-of-words representations?",
        expected_answer=(
            "Word embeddings represent words as dense vectors in a continuous space where "
            "semantically similar words lie close together, capturing meaning and context."
        ),
        expected_source="04_natural_language_processing.txt",
        key_terms=["dense", "vectors", "similar", "semantic"],
        category="conceptual",
    ),
    EvaluationQuestion(
        question_id="Q09",
        question="What is a hallucination in Generative AI?",
        expected_answer=(
            "A hallucination occurs when a generative AI model produces fluent and confident "
            "content that is factually incorrect or unsupported by real sources."
        ),
        expected_source="05_generative_ai_and_llms.txt",
        key_terms=["confident", "incorrect", "unsupported", "factually"],
        category="factual",
    ),
    EvaluationQuestion(
        question_id="Q10",
        question="What are the two main phases of a Retrieval-Augmented Generation (RAG) system?",
        expected_answer=(
            "A RAG system has an offline indexing phase (loading, chunking, embedding, storing) "
            "and an online query/generation phase (retrieving relevant chunks and generating a grounded answer)."
        ),
        expected_source="06_retrieval_augmented_generation.txt",
        key_terms=["indexing", "retrieving", "chunking", "generation"],
        category="factual",
    ),
    EvaluationQuestion(
        question_id="Q11",
        question="Why does chunk overlap matter when splitting documents for RAG?",
        expected_answer=(
            "Chunk overlap preserves context across chunk boundaries so sentences or ideas "
            "split between adjacent chunks are not lost during retrieval."
        ),
        expected_source="06_retrieval_augmented_generation.txt",
        key_terms=["overlap", "boundaries", "context", "lost"],
        category="conceptual",
    ),
    EvaluationQuestion(
        question_id="Q12",
        question="What is the capital city of Mars according to the uploaded documents?",
        expected_answer=(
            "The information is not available in the provided documents."
        ),
        expected_source="",
        key_terms=["not available", "not find", "cannot", "no information", "provided documents"],
        category="negative",
    ),
]
