"""CPU-first, revision-pinned local Sentence Transformers embeddings."""

from collections.abc import Sequence
from typing import Protocol

import numpy as np
from numpy.typing import NDArray

MODEL_ID = "sentence-transformers/all-MiniLM-L6-v2"
MODEL_REVISION = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
DIMENSIONS = 384
VectorMatrix = NDArray[np.float32]


class Embedder(Protocol):
    key: str

    def encode(self, texts: Sequence[str]) -> VectorMatrix: ...


class MiniLM:
    key = f"{MODEL_ID}@{MODEL_REVISION}:224x4-v1"

    def __init__(self, *, device: str = "cpu", local_files_only: bool = False) -> None:
        try:
            from sentence_transformers import SentenceTransformer
        except ImportError as exc:
            raise RuntimeError(
                "Install the semantic extra to use hybrid matching."
            ) from exc
        if device not in {"cpu", "mps"}:
            raise ValueError("Select cpu or mps for MiniLM.")
        self.model = SentenceTransformer(
            MODEL_ID,
            revision=MODEL_REVISION,
            device=device,
            trust_remote_code=False,
            model_kwargs={"use_safetensors": True},
            local_files_only=local_files_only,
        )

    def encode(self, texts: Sequence[str]) -> VectorMatrix:
        if not texts:
            return np.empty((0, DIMENSIONS), dtype=np.float32)
        segments = []
        counts = []
        spans = []
        tokenizer = self.model.tokenizer
        for text in texts:
            tokens = tokenizer.encode(
                text, add_special_tokens=False, truncation=True, max_length=896
            )
            start = len(segments)
            for offset in range(0, max(len(tokens), 1), 224):
                chunk = tokens[offset : offset + 224]
                segments.append(tokenizer.decode(chunk, skip_special_tokens=True))
                counts.append(len(chunk) or 1)
            spans.append((start, len(segments)))

        vectors = np.asarray(
            self.model.encode(
                segments,
                batch_size=16,
                normalize_embeddings=True,
                show_progress_bar=False,
                convert_to_numpy=True,
            ),
            dtype=np.float32,
        )
        output = np.stack(
            [
                np.average(vectors[start:end], axis=0, weights=counts[start:end])
                for start, end in spans
            ]
        ).astype(np.float32)
        norms = np.linalg.norm(output, axis=1, keepdims=True)
        return output / np.maximum(norms, np.finfo(np.float32).eps)
