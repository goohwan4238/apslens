"""Vector store service using ChromaDB."""

from typing import Any, Dict, List, Optional

import chromadb
from chromadb.config import Settings as ChromaSettings

from app.config import get_settings

# Global ChromaDB client
_chroma_client = None
_collection = None

# Cache for target-specific collections
_target_collections: Dict[str, Any] = {}

# Default collection name (for backwards compatibility)
COLLECTION_NAME = "schema_embeddings"


async def init_vector_store():
    """Initialize ChromaDB connection."""
    global _chroma_client, _collection

    settings = get_settings()

    # Priority: HttpClient (server) > PersistentClient (local file) > In-memory
    try:
        # Try connecting to ChromaDB server first
        _chroma_client = chromadb.HttpClient(
            host=settings.chroma_host,
            port=settings.chroma_port,
            settings=ChromaSettings(anonymized_telemetry=False),
        )
        # Test connection
        _chroma_client.heartbeat()
        _collection = _chroma_client.get_or_create_collection(
            name=COLLECTION_NAME,
            metadata={"description": "Database schema embeddings"},
        )
        print(f"ChromaDB initialized (server): {settings.chroma_url}")
    except Exception as e:
        print(f"ChromaDB server connection failed: {e}")
        try:
            # Fallback to PersistentClient (data survives restarts)
            import os
            persist_dir = settings.chroma_persist_directory
            os.makedirs(persist_dir, exist_ok=True)
            _chroma_client = chromadb.PersistentClient(
                path=persist_dir,
                settings=ChromaSettings(anonymized_telemetry=False),
            )
            _collection = _chroma_client.get_or_create_collection(
                name=COLLECTION_NAME,
                metadata={"description": "Database schema embeddings"},
            )
            print(f"ChromaDB initialized (persistent): {persist_dir}")
        except Exception as e2:
            print(f"ChromaDB persistent client failed: {e2}")
            # Last resort: in-memory (data lost on restart)
            _chroma_client = chromadb.Client()
            _collection = _chroma_client.get_or_create_collection(
                name=COLLECTION_NAME,
                metadata={"description": "Database schema embeddings"},
            )
            print("Using in-memory ChromaDB (data will be lost on restart)")


def get_collection(target_name: Optional[str] = None):
    """Get ChromaDB collection.

    Args:
        target_name: Target database name. If None, returns the default collection.

    Returns:
        ChromaDB collection for the target
    """
    if target_name is None:
        return _collection

    # Return cached collection if available
    if target_name in _target_collections:
        return _target_collections[target_name]

    # Create new collection for target
    if _chroma_client is None:
        return _collection

    collection_name = f"schema_embeddings_{target_name}"
    try:
        collection = _chroma_client.get_or_create_collection(
            name=collection_name,
            metadata={"description": f"Schema embeddings for {target_name}"},
        )
        _target_collections[target_name] = collection
        return collection
    except Exception as e:
        print(f"Failed to create collection for {target_name}: {e}")
        return _collection


def get_chroma_client():
    """Get the ChromaDB client."""
    return _chroma_client


def clear_target_collection_cache():
    """Clear the target collection cache."""
    _target_collections.clear()


class VectorStoreService:
    """Vector store service for schema embeddings."""

    def __init__(self, target_name: Optional[str] = None):
        """Initialize vector store service.

        Args:
            target_name: Target database name for target-specific collections.
                        If None, uses the default collection.
        """
        self.target_name = target_name
        self.collection = get_collection(target_name)
        self.settings = get_settings()

    async def store_schema(
        self,
        tables: List[Dict[str, Any]],
        user_descriptions: Optional[Dict[str, Any]] = None,
    ) -> int:
        """
        Store table schema information in vector store.

        Args:
            tables: List of table information dictionaries
            user_descriptions: Optional dict from SchemaDescriptionService.get_descriptions_for_vectorization()
                              Format: {table_name: (table_desc, table_keywords, [(col_name, col_desc, col_keywords), ...])}

        Returns:
            Number of documents stored
        """
        from openai import OpenAI

        client = OpenAI(api_key=self.settings.openai_api_key)

        documents = []
        metadatas = []
        ids = []
        embeddings = []

        user_descriptions = user_descriptions or {}

        for table in tables:
            table_name = table["name"]
            columns = table.get("columns", [])
            foreign_keys = table.get("foreign_keys", [])

            # Create document text with column info
            column_info = ", ".join(
                f"{c['name']}({c['type']})" for c in columns
            )
            doc_text = f"Table: {table_name}. Columns: {column_info}"

            # Add FK relationship info
            if foreign_keys:
                fk_info = "; ".join(
                    f"{fk['column']}→{fk['references_table']}.{fk['references_column']}"
                    for fk in foreign_keys
                )
                doc_text += f". Foreign Keys: {fk_info}"

            # Add PostgreSQL description if available
            if table.get("description"):
                doc_text += f". DB Description: {table['description']}"

            # Merge user-defined descriptions and keywords
            user_desc_data = user_descriptions.get(table_name)
            if user_desc_data:
                table_desc, table_keywords, column_descs = user_desc_data

                # Add user table description
                if table_desc:
                    doc_text += f". Description: {table_desc}"

                # Add table-level keywords
                if table_keywords:
                    doc_text += f". Keywords: {', '.join(table_keywords)}"

                # Add column descriptions
                for col_name, col_desc, col_keywords in column_descs:
                    doc_text += f". Column {col_name}: {col_desc}"
                    if col_keywords:
                        doc_text += f" (keywords: {', '.join(col_keywords)})"

            # Generate embedding
            response = client.embeddings.create(
                input=doc_text,
                model=self.settings.embedding_model,
            )
            embedding = response.data[0].embedding

            # Build metadata
            metadata = {
                "table_name": table_name,
                "schema": table.get("schema", "public"),
                "type": "table",
                "columns": ",".join(c["name"] for c in columns),
            }

            # Add FK info to metadata
            if foreign_keys:
                fk_metadata = "; ".join(
                    f"{fk['column']}→{fk['references_table']}.{fk['references_column']}"
                    for fk in foreign_keys
                )
                metadata["foreign_keys"] = fk_metadata

            # Add user keywords to metadata for filtering
            if user_desc_data:
                _, table_keywords, _ = user_desc_data
                if table_keywords:
                    metadata["keywords"] = ",".join(table_keywords)

            documents.append(doc_text)
            metadatas.append(metadata)
            ids.append(f"table_{table_name}")
            embeddings.append(embedding)

        # Upsert to ChromaDB
        if documents:
            self.collection.upsert(
                documents=documents,
                metadatas=metadatas,
                ids=ids,
                embeddings=embeddings,
            )

        return len(documents)

    async def update_single_table(
        self,
        table_name: str,
        table_info: Dict[str, Any],
        table_desc: Optional[str] = None,
        table_keywords: Optional[List[str]] = None,
        column_descriptions: Optional[List[tuple]] = None,
    ) -> bool:
        """
        Update vector for a single table (used when description is saved).

        Args:
            table_name: Table name
            table_info: Table info dict with columns
            table_desc: User-defined table description
            table_keywords: User-defined keywords
            column_descriptions: List of (col_name, col_desc, col_keywords) tuples

        Returns:
            True if successful
        """
        from openai import OpenAI

        client = OpenAI(api_key=self.settings.openai_api_key)

        columns = table_info.get("columns", [])
        foreign_keys = table_info.get("foreign_keys", [])

        column_info = ", ".join(
            f"{c['name']}({c['type']})" for c in columns
        )
        doc_text = f"Table: {table_name}. Columns: {column_info}"

        # Add FK relationship info
        if foreign_keys:
            fk_info = "; ".join(
                f"{fk['column']}→{fk['references_table']}.{fk['references_column']}"
                for fk in foreign_keys
            )
            doc_text += f". Foreign Keys: {fk_info}"

        # Add PostgreSQL description
        if table_info.get("description"):
            doc_text += f". DB Description: {table_info['description']}"

        # Add user description
        if table_desc:
            doc_text += f". Description: {table_desc}"

        # Add keywords
        if table_keywords:
            doc_text += f". Keywords: {', '.join(table_keywords)}"

        # Add column descriptions
        if column_descriptions:
            for col_name, col_desc, col_keywords in column_descriptions:
                doc_text += f". Column {col_name}: {col_desc}"
                if col_keywords:
                    doc_text += f" (keywords: {', '.join(col_keywords)})"

        # Generate embedding
        response = client.embeddings.create(
            input=doc_text,
            model=self.settings.embedding_model,
        )
        embedding = response.data[0].embedding

        # Build metadata
        metadata = {
            "table_name": table_name,
            "schema": table_info.get("schema", "public"),
            "type": "table",
            "columns": ",".join(c["name"] for c in columns),
        }
        # Add FK info to metadata
        if foreign_keys:
            fk_metadata = "; ".join(
                f"{fk['column']}→{fk['references_table']}.{fk['references_column']}"
                for fk in foreign_keys
            )
            metadata["foreign_keys"] = fk_metadata

        if table_keywords:
            metadata["keywords"] = ",".join(table_keywords)

        # Upsert single table
        self.collection.upsert(
            documents=[doc_text],
            metadatas=[metadata],
            ids=[f"table_{table_name}"],
            embeddings=[embedding],
        )

        return True

    async def search(
        self,
        query: str,
        top_k: int = 5,
    ) -> List[Dict[str, Any]]:
        """
        Search for relevant schema information.

        Args:
            query: Search query
            top_k: Number of results to return

        Returns:
            List of search results
        """
        # Check if collection is initialized
        if self.collection is None:
            # Try to initialize vector store
            await init_vector_store()
            self.collection = get_collection(self.target_name)
            if self.collection is None:
                print("[VectorStore] Collection not initialized, returning empty results")
                return []

        from openai import OpenAI

        client = OpenAI(api_key=self.settings.openai_api_key)

        # Generate query embedding
        response = client.embeddings.create(
            input=query,
            model=self.settings.embedding_model,
        )
        query_embedding = response.data[0].embedding

        # Search ChromaDB
        results = self.collection.query(
            query_embeddings=[query_embedding],
            n_results=top_k,
            include=["documents", "metadatas", "distances"],
        )

        # Format results
        formatted_results = []
        if results["documents"] and results["documents"][0]:
            for i, doc in enumerate(results["documents"][0]):
                metadata = results["metadatas"][0][i] if results["metadatas"] else {}
                distance = results["distances"][0][i] if results["distances"] else 0

                formatted_results.append({
                    "table_name": metadata.get("table_name", ""),
                    "content": doc,
                    "similarity": 1 - distance,  # Convert distance to similarity
                    "metadata": metadata,
                })

        return formatted_results

    async def get_tables_by_names(
        self,
        table_names: List[str],
    ) -> List[Dict[str, Any]]:
        """
        Get table information by table names directly (no embedding search).

        Args:
            table_names: List of table names to retrieve

        Returns:
            List of table information dictionaries
        """
        if not table_names:
            return []

        # Check if collection is initialized
        if self.collection is None:
            await init_vector_store()
            self.collection = get_collection(self.target_name)
            if self.collection is None:
                print("[VectorStore] Collection not initialized, returning empty results")
                return []

        # Build list of IDs to fetch
        table_ids = [f"table_{name}" for name in table_names]

        try:
            # Get tables by their IDs
            results = self.collection.get(
                ids=table_ids,
                include=["documents", "metadatas"],
            )

            # Format results
            formatted_results = []
            if results["documents"]:
                for i, doc in enumerate(results["documents"]):
                    metadata = results["metadatas"][i] if results["metadatas"] else {}
                    table_name = metadata.get("table_name", "")

                    formatted_results.append({
                        "table_name": table_name,
                        "content": doc,
                        "similarity": 0.8,  # Referenced tables get a fixed relevance score
                        "metadata": metadata,
                        "is_referenced": True,  # Mark as referenced table
                    })

            return formatted_results

        except Exception as e:
            import logging
            logging.getLogger(__name__).warning(
                f"Failed to get tables by names: {e}"
            )
            return []

    async def delete_all(self):
        """Delete all documents from the collection."""
        # Get all IDs and delete
        all_data = self.collection.get()
        if all_data["ids"]:
            self.collection.delete(ids=all_data["ids"])
