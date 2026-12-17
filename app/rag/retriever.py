"""Two-stage HyDE + Cross-Encoder retriever with ACL & safety filtering."""

from __future__ import annotations

from functools import lru_cache
from typing import List, Optional, Tuple

from langchain_core.documents import Document
from sentence_transformers import CrossEncoder

from core.config import filter_allowed_roles, get_user_context, settings
from core.security import sanitize_retrieved_context
from rag.hyde import generate_hypothetical_schema_query
from rag.vectorstore import search_catalog_with_acls, vectorstore


@lru_cache(maxsize=1)
def get_reranker() -> CrossEncoder:
    """Load and cache the CrossEncoder reranker configured in ``.env``."""
    return CrossEncoder(settings.reranker_model, device="cpu")


def rerank_documents(
    user_question: str,
    candidate_docs: List[Document],
    top_k: int = settings.final_top_k,
) -> List[Tuple[Document, float]]:
    """Rerank candidate documents with a CrossEncoder."""
    if not candidate_docs:
        return []

    pairs = [(user_question, doc.page_content) for doc in candidate_docs]
    scores = get_reranker().predict(
        pairs,
        batch_size=8,
        show_progress_bar=False,
    )

    scored_documents = [
        (doc, float(score))
        for doc, score in zip(candidate_docs, scores)
    ]
    scored_documents.sort(key=lambda item: item[1], reverse=True)
    return scored_documents[:top_k]


def assemble_schema_context(
    ranked_documents: List[Tuple[Document, float]],
) -> str:
    """Format and sanitize retrieved documents into prompt context."""
    if not ranked_documents:
        return "No relevant schema documents were found."

    sections = []
    for rank, (doc, score) in enumerate(ranked_documents, start=1):
        source_name = doc.metadata.get(
            "filename", doc.metadata.get("table_name", "unknown")
        )
        doc_type = doc.metadata.get("document_type", "unknown")
        safe_content = sanitize_retrieved_context(doc.page_content.strip())

        sections.append(
            f"""
[SOURCE: {source_name}]
[TYPE: {doc_type}]
[RANK: {rank}]
[RELEVANCE_SCORE: {score:.4f}]

{safe_content}
""".strip()
        )

    return "\n\n---\n\n".join(sections)


def get_grounded_schema_context(
    user_question: str,
    tenant_id: Optional[str] = None,
    user_roles: Optional[List[str]] = None,
    user_id: Optional[str] = None,
) -> str:
    """Retrieve, rerank, and sanitize grounded schema/policy context."""
    if not user_question or not user_question.strip():
        raise ValueError("User question cannot be empty.")

    if user_id and (not tenant_id or user_roles is None):
        ctx = get_user_context(user_id)
        tenant_id = tenant_id or ctx["tenant_id"]
        user_roles = ctx["roles"] if user_roles is None else user_roles

    effective_tenant = (tenant_id or settings.default_tenant_id).strip()
    effective_roles = filter_allowed_roles(user_roles or [])

    if not effective_tenant:
        raise ValueError("Tenant ID cannot be empty.")
    if not effective_roles:
        raise ValueError("At least one valid user role is required.")

    hypothetical_query = generate_hypothetical_schema_query(user_question)

    candidate_docs = search_catalog_with_acls(
        vectorstore,
        hypothetical_query,
        effective_tenant,
        effective_roles,
        top_k=settings.candidate_top_k,
    )

    if not candidate_docs:
        return (
            "No relevant schema documents were found "
            "for this tenant and role."
        )

    ranked_documents = rerank_documents(
        user_question=user_question,
        candidate_docs=candidate_docs,
        top_k=settings.final_top_k,
    )

    # Ensure at least top-2 table-schema catalog docs are included alongside PDFs
    included_ids = {id(doc) for doc, _ in ranked_documents}
    catalog_in_top = [
        doc
        for doc, _ in ranked_documents
        if doc.metadata.get("document_type") == "enterprise_data_catalog"
    ]
    if len(catalog_in_top) < 2:
        needed = 2 - len(catalog_in_top)
        catalog_candidates = [
            doc
            for doc in candidate_docs
            if doc.metadata.get("document_type") == "enterprise_data_catalog"
            and id(doc) not in included_ids
        ]
        if catalog_candidates:
            ranked_catalog = rerank_documents(
                user_question=user_question,
                candidate_docs=catalog_candidates,
                top_k=needed,
            )
            ranked_documents.extend(ranked_catalog)

    return assemble_schema_context(ranked_documents)
