"""Bounded, pooled query encoding. Never send document batches or fall back to torch."""

import time
from threading import Lock

import httpx
import numpy as np
from loguru import logger

from philoagents.config import settings
from philoagents.infrastructure.trial_budget import embedding_allowed


URL = "https://api.siliconflow.cn/v1/embeddings"


class HostedEncoder:
    def __init__(self):
        self._client = None
        self._lock = Lock()
        self._retry_at = 0.0

    def available(self):
        with self._lock:
            return (
                bool(settings.SILICONFLOW_API_KEY.strip())
                and time.monotonic() >= self._retry_at
            )

    def close(self):
        with self._lock:
            if self._client is not None:
                self._client.close()
                self._client = None
            self._retry_at = 0.0

    def query(self, text, model, dim):
        if not self.available() or not embedding_allowed(model):
            return None
        with self._lock:
            if self._client is None:
                self._client = httpx.Client(
                    timeout=httpx.Timeout(settings.EMBEDDING_TIMEOUT_SECONDS, pool=0.1),
                    limits=httpx.Limits(max_connections=8, max_keepalive_connections=4),
                )
            client = self._client
        try:
            response = client.post(
                URL,
                headers={
                    "Authorization": "Bearer " + settings.SILICONFLOW_API_KEY.strip()
                },
                json={"model": model, "input": text, "encoding_format": "float"},
            )
            response.raise_for_status()
            payload = response.json()
            if payload.get("model", model) != model or len(payload["data"]) != 1:
                raise ValueError("Unexpected model or batch")
            item = payload["data"][0]
            if item.get("index", 0) != 0:
                raise ValueError("Wrong embedding index")
            vector = np.asarray(item["embedding"], dtype=np.float64)
            if vector.shape != (dim,) or not np.isfinite(vector).all():
                raise ValueError("Invalid vector")
            norm = np.linalg.norm(vector)
            if not np.isfinite(norm) or norm < 1e-8:
                raise ValueError("Invalid norm")
            return (vector / norm).astype(np.float32)
        except httpx.PoolTimeout:
            # Local saturation should only skip this request.
            return None
        except (
            httpx.HTTPError,
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            AttributeError,
            OverflowError,
        ) as exc:
            with self._lock:
                self._retry_at = time.monotonic() + settings.EMBEDDING_COOLDOWN_SECONDS
            reason = (
                exc.response.status_code
                if isinstance(exc, httpx.HTTPStatusError)
                else type(exc).__name__
            )
            logger.warning(
                "SiliconFlow retrieval paused for {}s ({})",
                settings.EMBEDDING_COOLDOWN_SECONDS,
                reason,
            )
            return None


hosted = HostedEncoder()
