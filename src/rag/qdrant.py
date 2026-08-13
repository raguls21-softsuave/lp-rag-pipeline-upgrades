from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams, PointStruct
import uuid
from typing import List, Dict, Any, Optional


class QdrantService:

    COLLECTION_NAME = "documents"
    VECTOR_DIM = 768  # default dim

    def __init__(self, host: str = "localhost", port: int = 6333):
        self.client = QdrantClient(host=host, port=port)

    def _collection_for_model(self, base: str, embedding_model: Optional[str]) -> str:
        if embedding_model:
            safe = embedding_model.replace("/", "_").replace("-", "_")
            return f"{base}_{safe}"
        return base

    def create_collection(self, collection_name: str = COLLECTION_NAME, dim: int = VECTOR_DIM, embedding_model: Optional[str] = None) -> str:
        effective = self._collection_for_model(collection_name, embedding_model)
        existing = [c.name for c in self.client.get_collections().collections]
        if effective not in existing:
            self.client.create_collection(
                collection_name=effective,
                vectors_config=VectorParams(size=dim, distance=Distance.COSINE),
            )
        return effective

    def insert_data(self, collection_name: str, embeddings: List, texts: List[str], metadatas: Optional[List[Dict[str, Any]]] = None) -> int:
        points = []
        metadatas = metadatas or [{} for _ in texts]
        for embedding, text, md in zip(embeddings, texts, metadatas):
            vec = embedding.tolist() if hasattr(embedding, "tolist") else embedding
            payload = {"text": text}
            payload.update(md)
            points.append(
                PointStruct(
                    id=str(uuid.uuid4()),
                    vector=vec,
                    payload=payload,
                )
            )
        self.client.upsert(collection_name=collection_name, points=points)
        return len(points)

    def search(self, query_embedding: List[float], collection_name: str = COLLECTION_NAME, top_k: int = 5) -> List[Dict[str, Any]]:
        """Return list of hits with provenance: id, score, payload"""
        # use search for vector similarity
        try:
            response = self.client.search(
                collection_name=collection_name,
                query_vector=query_embedding,
                limit=top_k,
                with_payload=True,
            )
        except Exception:
            # fallback to older API
            response = self.client.query_points(
                collection_name=collection_name,
                query=query_embedding,
                limit=top_k,
                with_payload=True,
            )

        results = []
        for hit in response:
            # depending on qdrant-client version, hit may be SearchResult or PointStruct
            try:
                point_id = getattr(hit, "id", None) or hit.id
            except Exception:
                point_id = None
            try:
                score = getattr(hit, "score", None) or hit.score
            except Exception:
                score = None
            try:
                payload = getattr(hit, "payload", None) or hit.payload
            except Exception:
                payload = {}
            results.append({
                "id": point_id,
                "score": float(score) if score is not None else 0.0,
                "payload": payload,
            })
        return results

