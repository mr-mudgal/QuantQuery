
from functools import lru_cache
from typing import List, Tuple

import chromadb
from sentence_transformers import CrossEncoder
from langchain_core.documents import Document
from langchain_ollama import OllamaEmbeddings
from langchain_chroma import Chroma

from rag.hyde import generate_hypothetical_schema_query
from rag.vectorstore import search_catalog_with_acls, vectorstore


# --------------------------------------------------
# VECTOR STORE CONFIGURATION
# --------------------------------------------------

EMBEDDING_MODEL = "nomic-embed-text"
OLLAMA_BASE_URL = "http://localhost:11434"

COLLECTION_NAME = "enterprise_data_catalog"

CHROMA_CLIENT = chromadb.EphemeralClient()

EMBEDDINGS = OllamaEmbeddings(
    model=EMBEDDING_MODEL,
    base_url=OLLAMA_BASE_URL,
)

# --------------------------------------------------
# RETRIEVAL CONFIGURATION
# --------------------------------------------------

CANDIDATE_TOP_K = 10
FINAL_TOP_K = 3

RERANKER_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"


@lru_cache(maxsize=1)
def get_reranker() -> CrossEncoder:
    return CrossEncoder(
        RERANKER_MODEL,
        device="cpu",
    )


def rerank_documents(
    user_question: str,
    candidate_docs: List[Document],
    top_k: int = FINAL_TOP_K,
) -> List[Tuple[Document, float]]:

    if not candidate_docs:
        return []

    pairs = [
        (user_question, doc.page_content)
        for doc in candidate_docs
    ]

    scores = get_reranker().predict(
        pairs,
        batch_size=8,
        show_progress_bar=False,
    )

    scored_documents = [
        (doc, float(score))
        for doc, score in zip(candidate_docs, scores)
    ]

    scored_documents.sort(
        key=lambda item: item[1],
        reverse=True,
    )

    return scored_documents[:top_k]


def assemble_schema_context(
    ranked_documents: List[Tuple[Document, float]],
) -> str:

    if not ranked_documents:
        return "No relevant schema documents were found."

    sections = []

    for rank, (doc, score) in enumerate(ranked_documents, start=1):
        table_name = doc.metadata.get("table_name", "unknown")

        sections.append(
            f"""
[TABLE: {table_name}]
[RANK: {rank}]
[RELEVANCE_SCORE: {score:.4f}]

{doc.page_content.strip()}
""".strip()
        )

    return "\n\n---\n\n".join(sections)


def get_grounded_schema_context(
    user_question: str,
    tenant_id: str,
    user_roles: List[str],
) -> str:

    if not user_question or not user_question.strip():
        raise ValueError("User question cannot be empty.")

    if not tenant_id or not tenant_id.strip():
        raise ValueError("Tenant ID cannot be empty.")

    if not user_roles:
        raise ValueError("At least one user role is required.")

    # Stage 1: HyDE + ACL-filtered candidate retrieval
    hypothetical_query = generate_hypothetical_schema_query(
        user_question
    )

    candidate_docs = search_catalog_with_acls(
        vectorstore,
        hypothetical_query,
        tenant_id,
        user_roles,
        top_k=CANDIDATE_TOP_K,
    )

    if not candidate_docs:
        return "No relevant schema documents were found for this tenant and role."

    # Stage 2: Cross-Encoder reranking
    ranked_documents = rerank_documents(
        user_question=user_question,
        candidate_docs=candidate_docs,
        top_k=FINAL_TOP_K,
    )

    # Stage 3: Context assembly
    return assemble_schema_context(ranked_documents)
