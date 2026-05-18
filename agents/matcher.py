"""Resume ↔ JD semantic match using sentence-transformers cosine similarity."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np
from pypdf import PdfReader
from sentence_transformers import SentenceTransformer

from agents.storage import Job
from config import settings

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"


@lru_cache(maxsize=1)
def _model() -> SentenceTransformer:
    return SentenceTransformer(MODEL_NAME)


def _read_resume(path: Path) -> str:
    if path.suffix.lower() == ".pdf":
        reader = PdfReader(path.as_posix())
        return "\n".join(p.extract_text() or "" for p in reader.pages)
    return path.read_text()


@lru_cache(maxsize=1)
def _resume_embedding() -> np.ndarray:
    text = _read_resume(settings.resume_path)
    return _model().encode(text, normalize_embeddings=True)


def score_jobs(jobs: list[Job]) -> list[Job]:
    if not jobs:
        return jobs
    resume_vec = _resume_embedding()
    jd_texts = [f"{j.title}\n{j.description}" for j in jobs]
    jd_vecs = _model().encode(jd_texts, normalize_embeddings=True, batch_size=16)
    for job, vec in zip(jobs, jd_vecs):
        job.match_score = float(np.dot(resume_vec, vec))
    return jobs
