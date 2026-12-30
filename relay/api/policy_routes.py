"""Policy search and optional cited explanations."""

import time

from fastapi import HTTPException

from relay.copilot.ollama import explain
from relay.policies.embeddings import MODEL
from relay.policies.index import REGIONS

from .requests import PolicySearchRequest


def attach(api, index):
    @api.get("/api/info")
    def info():
        return {
            "mode": index.mode,
            "topics": index.topics,
            "regions": REGIONS,
            "documents": len(index.docs),
            "model": MODEL if index.encoder else None,
            "generation": index.digest[:10],
        }

    @api.post("/api/search")
    def search(body: PolicySearchRequest):
        start = time.perf_counter()
        try:
            result = index.search(**body.model_dump(exclude={"gemma"}))
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        result["elapsed_ms"] = round(1000 * (time.perf_counter() - start), 1)
        if body.gemma and result["results"] and not result["unavailable"]:
            try:
                result["summary"] = explain(result)
                if not result["summary"]:
                    result["notice"] = "Gemma returned no usable cited answer. Review the sources."
            except (OSError, ValueError, KeyError, TypeError):
                result["notice"] = "Gemma is unavailable. Retrieved sources are still shown."
        return result
