"""Optional local knowledge index. Corpus uploads require explicit build_index()."""
import json
import os
import pickle
import tempfile
import threading
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
from openai import OpenAI

from config import config
from core.retrieval import clamp_limit, normalize_query


class RAGService:
    def __init__(self, knowledge_name="terraria", *, base_dir=None, client=None,
                 batch_size=32, batch_chars=12000):
        if not knowledge_name or Path(knowledge_name).name != knowledge_name or knowledge_name in {".", ".."}:
            raise ValueError("knowledge_name must be a directory name")
        self.knowledge_name = knowledge_name
        self.base_dir = str(Path(base_dir) if base_dir is not None else
                            Path(config.PROJECT_ROOT) / "data" / "knowledge_base" / knowledge_name)
        self.raw_data_path = os.path.join(self.base_dir, "raw_data.json")
        self.index_path = os.path.join(self.base_dir, "knowledge_index.pkl")
        self.client = client
        self.embedding_model = config.EMBEDDING_MODEL_ID
        self.batch_size = max(1, min(64, int(batch_size)))
        self.batch_chars = max(128, min(32000, int(batch_chars)))
        self._snapshot = ([], None)
        self._build_lock = threading.RLock()
        self.last_error = None
        self._load_or_build_index()

    @property
    def chunks(self):
        return self._snapshot[0]

    @property
    def embeddings(self):
        return self._snapshot[1]

    @staticmethod
    def _validate_vectors(vectors, count):
        array = np.asarray(vectors, dtype="float32")
        if (array.ndim != 2 or len(array) != count or array.shape[1] == 0
                or not np.isfinite(array).all() or np.any(np.linalg.norm(array, axis=1) == 0)):
            raise ValueError("invalid embedding response")
        return array

    def _load_or_build_index(self):
        # Keep the legacy entry point, but startup never builds/uploads data.
        if not os.path.exists(self.index_path):
            return
        try:
            # Compatibility: this file is a trusted local artifact, never an upload.
            with open(self.index_path, "rb") as handle:
                data = pickle.load(handle)
            chunks = data["chunks"]
            if not isinstance(chunks, list) or not chunks or any(
                not isinstance(c, dict) or not isinstance(c.get("text"), str)
                or not isinstance(c.get("metadata"), dict) for c in chunks
            ):
                raise ValueError("invalid index")
            vectors = self._validate_vectors(data["embeddings"], len(chunks))
            self._snapshot = (chunks, vectors)
        except Exception:
            self.last_error = "invalid_index"

    def _embed(self, texts):
        if self.client is None:
            self.client = OpenAI(api_key=config.EMBEDDING_API_KEY,
                                 base_url=config.EMBEDDING_BASE_URL,
                                 timeout=30.0, max_retries=0)
        response = self.client.embeddings.create(input=texts, model=self.embedding_model)
        rows = list(response.data)
        indices = [row.index for row in rows]
        if sorted(indices) != list(range(len(texts))):
            raise ValueError("invalid embedding indices")
        vectors = [row.embedding for row in sorted(rows, key=lambda row: row.index)]
        return self._validate_vectors(vectors, len(texts))

    def _chunks_from_corpus(self, raw):
        if not isinstance(raw, list):
            raise ValueError("corpus must be a list")
        chunks, texts = [], []
        for page in raw:
            title = str(page["title"])[:128]
            url = str(page.get("url", ""))[:2048]
            for section in page["sections"]:
                heading = str(section.get("heading", ""))[:128]
                content = section["content"]
                if not isinstance(content, str):
                    raise ValueError("section content must be text")
                # Leave enough space for title/heading even with a small test budget.
                prefix = f"{title} - {heading}: "[:self.batch_chars // 2]
                size = min(2000, self.batch_chars - len(prefix))
                for start in range(0, len(content), size):
                    text = content[start:start + size]
                    chunks.append({"text": text, "metadata": {
                        "source": title, "section": heading, "url": url}})
                    texts.append(prefix + text)
        return chunks, texts

    def build_index(self):
        """Explicit corpus upload; publish only a validated complete snapshot."""
        with self._build_lock:
            temporary_path = None
            try:
                if not os.path.exists(self.raw_data_path):
                    self.last_error = "raw_data_missing"
                    return False
                with open(self.raw_data_path, "r", encoding="utf-8") as handle:
                    chunks, texts = self._chunks_from_corpus(json.load(handle))
                if not chunks:
                    self.last_error = "empty_corpus"
                    return False
                batches = []
                batch, chars = [], 0
                for text in texts:
                    if batch and (len(batch) >= self.batch_size or chars + len(text) > self.batch_chars):
                        batches.append(batch)
                        batch, chars = [], 0
                    batch.append(text)
                    chars += len(text)
                if batch:
                    batches.append(batch)
                vectors = [self._embed(batch) for batch in batches]
                matrix = self._validate_vectors(np.concatenate(vectors, axis=0), len(chunks))
                os.makedirs(self.base_dir, exist_ok=True)
                with tempfile.NamedTemporaryFile(mode="wb", dir=self.base_dir, suffix=".tmp",
                                                 delete=False) as handle:
                    temporary_path = handle.name
                    pickle.dump({"chunks": chunks, "embeddings": matrix}, handle)
                    handle.flush()
                    os.fsync(handle.fileno())
                os.replace(temporary_path, self.index_path)
                temporary_path = None
                self._snapshot = (chunks, matrix)
                self.last_error = None
                return True
            except Exception:
                self.last_error = "index_build_failed"
                print("[RAG] Index build failed; previous snapshot retained.")
                return False
            finally:
                if temporary_path and os.path.exists(temporary_path):
                    try:
                        os.unlink(temporary_path)
                    except OSError:
                        print("[RAG] Temporary index cleanup failed.")

    def search(self, query: str, top_k: int = 3) -> List[Dict[str, Any]]:
        chunks, vectors = self._snapshot
        if vectors is None or not chunks:
            return []
        try:
            query = normalize_query(query, 1000)
            query_vector = self._embed([query])[0]
            # Work for legacy providers whose embeddings are not normalized.
            scores = np.dot(vectors, query_vector) / (
                np.linalg.norm(vectors, axis=1) * np.linalg.norm(query_vector))
            indices = np.argsort(scores)[::-1][:clamp_limit(top_k, 3, 10)]
            results = [{"text": chunks[i]["text"], "metadata": chunks[i]["metadata"],
                        "score": float(scores[i])} for i in indices if scores[i] >= 0.3]
            self.last_error = None
            return results
        except Exception:
            self.last_error = "knowledge_search_failed"
            return []

    def format_results(self, results: List[Dict[str, Any]]) -> str:
        if not results:
            return ""
        lines = ["【知识库参考信息】"]
        for i, result in enumerate(results, 1):
            meta = result["metadata"]
            lines.append(f"{i}. 来源: {meta.get('source', '')} > {meta.get('section', '')}")
            lines.append(f"   内容: {result['text']}")
        return "\n".join(lines)
