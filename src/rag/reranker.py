import os
import requests
import time
from typing import List, Dict, Any

HF_API_URL = "https://api-inference.huggingface.co/models"
HF_API_KEY = os.environ.get("HF_API_KEY")


class Reranker:
    def __init__(self, model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2", hf_api_key: str = None):
        self.model = model
        self.api_key = hf_api_key or HF_API_KEY

    def rerank(self, query: str, docs: List[Dict[str, Any]], top_k: int = 5) -> List[Dict[str, Any]]:
        """docs: list of dicts with keys 'id' and 'text'"""
        if not self.api_key:
            # no API key -> return original order with marked reranked=False
            return [dict(d, reranked=False, new_score=d.get("score", 0.0)) for d in docs[:top_k]]

        headers = {"Authorization": f"******"}
        pairs = [[query, d.get("text", "")] for d in docs[:top_k]]
        payload = {"inputs": pairs}
        url = f"{HF_API_URL}/{self.model}"
        attempts = 3
        backoff = 1
        for attempt in range(attempts):
            try:
                resp = requests.post(url, headers=headers, json=pairs, timeout=30)
                resp.raise_for_status()
                data = resp.json()
                # data is expected to be list of scores or dicts
                new_scores = []
                if isinstance(data, list) and len(data) == len(pairs) and all(isinstance(x, (int, float)) for x in data):
                    new_scores = [float(x) for x in data]
                elif isinstance(data, list) and len(data) == len(pairs) and all(isinstance(x, dict) for x in data):
                    # sometimes returns [{'score': 7.8}, ...]
                    for item in data:
                        if "score" in item:
                            new_scores.append(float(item["score"]))
                        else:
                            new_scores.append(0.0)
                else:
                    # unexpected format
                    new_scores = [float(0.0) for _ in pairs]

                reranked = []
                for d, s in zip(docs[:top_k], new_scores):
                    new = dict(d)
                    new["new_score"] = float(s)
                    new["reranked"] = True
                    reranked.append(new)
                reranked.sort(key=lambda x: x["new_score"], reverse=True)
                return reranked
            except Exception as e:
                # transient error, backoff and retry
                if attempt < attempts - 1:
                    time.sleep(backoff)
                    backoff *= 2
                    continue
                else:
                    # give up: return original set
                    return [dict(d, reranked=False, new_score=d.get("score", 0.0)) for d in docs[:top_k]]
