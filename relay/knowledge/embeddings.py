"""Local BGE encoder and vector normalization."""

import math
import threading
from pathlib import Path

MODEL = "BAAI/bge-small-en-v1.5"
PREFIX = "Represent this sentence for searching relevant passages: "
DIMS = 384


def unit(vector):
    values = [float(x) for x in vector]
    length = math.sqrt(sum(x * x for x in values))
    if len(values) != DIMS or not math.isfinite(length) or length <= 0:
        raise ValueError("BGE must return a finite, nonzero 384-dimensional vector")
    return [v / length for v in values]


class BGE:
    def __init__(self):
        from fastembed import TextEmbedding

        self.encoder = TextEmbedding(
            model_name=MODEL, threads=2, cache_dir=str(Path.home() / ".cache" / "retail-hybrid")
        )
        self.lock = threading.Lock()

    def documents(self, texts):
        with self.lock:
            return [unit(v) for v in self.encoder.embed(texts, batch_size=8)]

    def query(self, text):
        return self.documents([PREFIX + text])[0]
