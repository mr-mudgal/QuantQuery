"""ChromaDB vector store & ACL-filtered indexing/search for QuantQuery."""

from __future__ import annotations

from typing import List, Optional

import chromadb
from langchain_chroma import Chroma
from langchain_ollama import OllamaEmbeddings

from core.config import filter_allowed_roles, settings
from rag.catalog import get_all_rag_documents

embeddings = OllamaEmbeddings(
    model=settings.embedding_model,
    base_url=settings.ollama_base_url,
)

chroma_client = chromadb.PersistentClient(
    path=str(settings.chroma_db_path)
)

vectorstore = Chroma(
    client=chroma_client,
    collection_name=settings.chroma_collection_name,
    embedding_function=embeddings,
    collection_metadata={"hnsw:space": "cosine"},
)


def index_enterprise_catalog(
    tenant_id: Optional[str] = None,
    include_pdfs: bool = True,
) -> int:
    """Index live DB catalog documents and PDF policy documents into Chroma."""
    if include_pdfs:
        documents = get_all_rag_documents(tenant_id=tenant_id)
    else:
        from rag.catalog import get_enterprise_catalog_documents

        documents = get_enterprise_catalog_documents(tenant_id=tenant_id)

    if not documents:
        raise ValueError("No catalog or PDF documents available to index.")

    ids = [
        f"{doc.metadata.get('document_type', 'doc')}_"
        f"{doc.metadata.get('tenant_id', 'global')}_"
        f"{doc.metadata.get('table_name', 'item')}_{i}"
        for i, doc in enumerate(documents)
    ]

    vectorstore.add_documents(documents=documents, ids=ids)

    print(
        f"Indexed {len(documents)} documents into "
        f"'{settings.chroma_collection_name}' at {settings.chroma_db_path}."
    )
    return len(documents)


def build_acl_filter(
    tenant_id: str,
    user_roles: List[str],
    include_inactive: Optional[bool] = None,
):
    """Build a Chroma metadata filter enforcing tenant, active status, and RBAC."""
    normalized_roles = filter_allowed_roles(user_roles)
    if not normalized_roles:
        raise ValueError("At least one valid user role is required.")

    role_filters = [
        {"allowed_roles": {"$contains": role}}
        for role in normalized_roles
    ]
    role_condition = (
        role_filters[0]
        if len(role_filters) == 1
        else {"$or": role_filters}
    )

    conditions = [
        {"tenant_id": {"$in": [tenant_id, "global"]}},
        role_condition,
    ]

    allow_inactive = (
        settings.include_inactive_docs
        if include_inactive is None
        else include_inactive
    )
    if not allow_inactive:
        conditions.append({"is_active": {"$eq": True}})

    return {"$and": conditions}


def search_catalog_with_acls(
    store,
    query: str,
    tenant_id: str,
    user_roles: List[str],
    top_k: int = settings.candidate_top_k,
):
    """Run ACL-filtered similarity search against Chroma."""
    acl_filter = build_acl_filter(tenant_id, user_roles)
    return store.similarity_search(
        query=query,
        k=top_k,
        filter=acl_filter,
    )


def inspect_catalog() -> None:
    """Print summary of indexed documents in Chroma."""
    collection = vectorstore._collection
    print("\n========== CHROMA CATALOG ==========")
    print("Collection:", settings.chroma_collection_name)
    print("Total documents:", collection.count())

    results = collection.get(include=["metadatas"])
    for metadata in results["metadatas"]:
        print(metadata)
    print("====================================\n")
