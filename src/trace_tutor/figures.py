"""Textbook figures: CLIP (ViT-B/32) + a small residual adapter trained on NCERT figures.

Adapter  f(x) = normalize(x + W x),  W in R^{512x512} initialised to 0 (so untrained = zero-shot
CLIP), one for the image side and one for the text side. Trained with symmetric InfoNCE on
(figure, weak caption) pairs from the *training chapters only* (scripts/run_clip_adapter.py).

Runtime uses (all optional - if data/figures is missing the app simply hides figures):
  * figures_for_evidence(question, evidence) -> textbook figures on the answer's pages
    (page match first, CLIP-ranked), i.e. image output grounded in the textbook;
  * search_by_image(pil_image) -> closest textbook figures/chapters for a student's photo.
Set TRACE_TUTOR_NO_CLIP=1 on small servers: figures still show (page order), photo match is off.
"""
from __future__ import annotations

import json
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import List, Optional

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
FIG_DIR = ROOT / "data/figures"
CLIP_NAME = "clip-ViT-B-32"
def clip_enabled() -> bool:
    """TRACE_TUTOR_NO_CLIP=1 keeps figures (page match) but never loads CLIP (~600 MB RAM)."""
    return os.environ.get("TRACE_TUTOR_NO_CLIP", "").strip() not in ("1", "true", "yes")


_JUNK = re.compile(r"Reprint\s*20\d\d-\d\d|^\s*\d+\s+|\s+\d+\s*$", re.I)


def clean_caption(c: str, max_words: int = 40) -> str:
    c = _JUNK.sub(" ", c or "")
    return " ".join(c.split()[:max_words])


class Adapter:
    """numpy forward pass of the trained torch adapter (no torch needed at runtime)."""

    def __init__(self, W_img: Optional[np.ndarray] = None, W_txt: Optional[np.ndarray] = None):
        self.W_img, self.W_txt = W_img, W_txt

    @staticmethod
    def _f(x, W):
        x = np.asarray(x, dtype=np.float32)
        if W is not None:
            x = x + x @ W.T
        return x / np.linalg.norm(x, axis=-1, keepdims=True).clip(1e-8)

    def img(self, x):
        return self._f(x, self.W_img)

    def txt(self, x):
        return self._f(x, self.W_txt)

    @classmethod
    def load(cls, path=FIG_DIR / "clip_adapter.npz"):
        if not Path(path).exists():
            return cls()
        d = np.load(path)
        return cls(d["W_img"], d["W_txt"])


@lru_cache(maxsize=1)
def clip_model():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(CLIP_NAME, device="cpu")


def encode_texts(texts: List[str]) -> np.ndarray:
    texts = [clean_caption(t, 40) or "picture" for t in texts]
    return clip_model().encode(texts, batch_size=64, convert_to_numpy=True, normalize_embeddings=True)


def encode_images(images, batch_size: int = 32) -> np.ndarray:
    return clip_model().encode(list(images), batch_size=batch_size, convert_to_numpy=True, normalize_embeddings=True)


class FigureIndex:
    def __init__(self):
        self.rows = [json.loads(l) for l in (FIG_DIR / "figures.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        self.adapter = Adapter.load()
        emb_path = FIG_DIR / "clip_index.npz"
        self.img_emb = np.load(emb_path)["img"] if emb_path.exists() else None  # raw CLIP image embeddings
        self.img_ad = self.adapter.img(self.img_emb) if self.img_emb is not None else None
        self.by_page = {}
        for i, r in enumerate(self.rows):
            self.by_page.setdefault((r["source_id"], int(r["page"])), []).append(i)

    @staticmethod
    def available() -> bool:
        return (FIG_DIR / "figures.jsonl").exists() and (FIG_DIR / "clip_index.npz").exists()

    def path(self, i) -> Path:
        return ROOT / self.rows[i]["path"]

    def figures_for_evidence(self, question: str, evidence, k: int = 2, min_sim: float = 0.2) -> List[dict]:
        """Figures printed on (or next to) the pages the answer came from, best match first."""
        cand = []
        for b in evidence or []:
            page = getattr(b, "page", None)
            try:
                page = int(page)
            except (TypeError, ValueError):
                m = re.search(r"_p(\d+)_a\d+$", getattr(b, "id", ""))
                page = int(m.group(1)) if m else None
            if page is None:
                continue
            for p in (page, page - 1, page + 1):
                cand += [i for i in self.by_page.get((b.source_id, p), []) if i not in cand]
        cand = [i for i in cand if self.path(i).exists()]
        if not cand:
            return []
        if self.img_ad is not None and len(cand) > 1 and clip_enabled():
            q = self.adapter.txt(encode_texts([question]))[0]
            sims = self.img_ad[cand] @ q
            order = [cand[j] for j in np.argsort(-sims)]
            sims = {i: float(s) for i, s in zip(cand, sims)}
        else:
            order, sims = cand, {i: 1.0 for i in cand}
        out = [dict(self.rows[i], score=sims[i], abs_path=str(self.path(i))) for i in order if sims[i] >= min_sim]
        return out[:k]

    def search_by_image(self, image, k: int = 3, grade: Optional[int] = None, subject: Optional[str] = None) -> List[dict]:
        if self.img_ad is None or not clip_enabled():
            return []
        q = self.adapter.img(encode_images([image.convert("RGB")]))[0]
        sims = self.img_ad @ q
        out = []
        for i in np.argsort(-sims):
            r = self.rows[i]
            if subject and r["subject"] != subject:
                continue
            if grade and int(r["grade"]) > int(grade):
                continue
            out.append(dict(r, score=float(sims[i]), abs_path=str(self.path(int(i)))))
            if len(out) >= k:
                break
        return out


@lru_cache(maxsize=1)
def figure_index() -> Optional[FigureIndex]:
    return FigureIndex() if FigureIndex.available() else None
