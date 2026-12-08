
import os
import chromadb

from langchain_chroma import Chroma
from langchain_ollama import OllamaEmbeddings

from rag.catalog import get_enterprise_catalog_documents


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

CHROMA_DB_PATH = "./chroma_db"
COLLECTION_NAME = "enterprise_data_catalog"

EMBEDDING_MODEL = "nomic-embed-text"
OLLAMA_BASE_URL = "http://localhost:11434"

DEFAULT_TENANT_ID = os.getenv(
    "ENTERPRISE_TENANT_ID",
    "tenant_001"
)


# --------------------------------------------------
# EMBEDDING MODEL
# --------------------------------------------------

embeddings = OllamaEmbeddings(
    model=EMBEDDING_MODEL,
    base_url=OLLAMA_BASE_URL,
)


# --------------------------------------------------
# PERSISTENT CHROMA CLIENT
# --------------------------------------------------

chroma_client = chromadb.PersistentClient(
    path=CHROMA_DB_PATH
)


vectorstore = Chroma(
    client=chroma_client,
    collection_name=COLLECTION_NAME,
    embedding_function=embeddings,
    collection_metadata={
        "hnsw:space": "cosine"
    },
)


# --------------------------------------------------
# INDEX CATALOG DOCUMENTS
# --------------------------------------------------

def index_enterprise_catalog(
    tenant_id: str = DEFAULT_TENANT_ID,
):
    documents = get_enterprise_catalog_documents()

    if not documents:
        raise ValueError("No catalog documents available.")

    # Ensure documents belong to the tenant being indexed.
    for doc in documents:
        doc.metadata["tenant_id"] = tenant_id

    # Avoid duplicate IDs when indexing repeatedly.
    ids = [
        f"{tenant_id}_{doc.metadata['table_name']}_{i}"
        for i, doc in enumerate(documents)
    ]

    vectorstore.add_documents(
        documents=documents,
        ids=ids,
    )

    print(f"Indexed {len(documents)} catalog documents.")
    print(f"Tenant: {tenant_id}")
    print(f"Collection: {COLLECTION_NAME}")


# --------------------------------------------------
# ACL FILTER
# --------------------------------------------------


def build_acl_filter(
    tenant_id: str,
    user_roles: list[str],
):
    if not user_roles:
        raise ValueError("At least one user role is required.")

    role_filters = [
        {"allowed_roles": {"$contains": role}}
        for role in user_roles
    ]

    # A single role does not need an $or operator.
    role_condition = (
        role_filters[0]
        if len(role_filters) == 1
        else {"$or": role_filters}
    )

    return {
        "$and": [
            {"tenant_id": {"$eq": tenant_id}},
            {"is_active": {"$eq": True}},
            role_condition,
        ]
    }


# --------------------------------------------------
# ACL-BASED SEARCH
# --------------------------------------------------

def search_catalog_with_acls(
    vectorstore,
    query: str,
    tenant_id: str,
    user_roles: list[str],
    top_k: int = 10,
):
    acl_filter = build_acl_filter(
        tenant_id,
        user_roles,
    )

    return vectorstore.similarity_search(
        query=query,
        k=top_k,
        filter=acl_filter,
    )


# --------------------------------------------------
# DIAGNOSTICS
# --------------------------------------------------

def inspect_catalog():
    collection = vectorstore._collection

    print("\n========== CHROMA CATALOG ==========")
    print("Collection:", COLLECTION_NAME)
    print("Total documents:", collection.count())

    results = collection.get(
        include=["metadatas"]
    )

    for metadata in results["metadatas"]:
        print(metadata)

    print("====================================\n")
