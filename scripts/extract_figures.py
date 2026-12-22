"""Re-extract textbook figures + weak captions + chapter titles from the NCERT PDFs.

NCERT PDFs carry no figure captions in a machine-readable form, so each figure gets a
*weak caption* built from layout: a nearby block starting with "Fig"/"Figure" if there is
one, otherwise the text blocks directly above/below the image (<= 45 words). This is the
same distant-supervision idea used to train image-text adapters on textbooks.

Filters: tiny images (< 64 px side or < 1.5% of the page), and decorative images that
repeat (same bytes on > 3 pages: borders, mascots, icons).

Writes
  data/figures/<source_id>/<fig_id>.png
  data/figures/figures.jsonl   {fig_id, source_id, grade, subject, page, path, caption, w, h}
  data/chapters.json           {source_id: {title, grade, subject, chapter}}
Run: python scripts/extract_figures.py
"""
import hashlib
import json
import re
import sys
import unicodedata
from collections import Counter
from pathlib import Path

import pymupdf as fitz

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "src")]
sys.modules["_asyncio"] = None
from build_corpus_chapters import FOLDER_MAPPING as GRADE_MAPPING, discover_chapters  # noqa: E402

OUT = ROOT / "data/figures"
FIG_RE = re.compile(r"^\s*(fig\.?|figure)\s*\d", re.I)
WS = re.compile(r"\s+")


def clean(t: str) -> str:
    return WS.sub(" ", unicodedata.normalize("NFKC", t)).strip()


def _fix(t: str) -> str:
    t = re.sub(r"(?<=[A-Za-z])\ufffd(?=[a-z])", "'", t).replace("\ufffd", "-")
    return clean(t).replace("Refl ections", "Reflections").strip(" -:")


def chapter_title(doc) -> str:
    """Largest-font text on the first two pages = chapter title (+ subtitle if it ends in ':')."""
    spans = []
    for pno in range(min(2, len(doc))):
        for blk in doc[pno].get_text("dict")["blocks"]:
            for line in blk.get("lines", []):
                for sp in line["spans"]:
                    t = clean(sp["text"])
                    if len(t) >= 2 and re.search(r"[A-Za-z]{2}", t) and not re.fullmatch(r"(chapter|unit)?\s*\d+", t, re.I):
                        spans.append((round(sp["size"]), pno, t))
    if not spans:
        return ""
    page = min(p for s_, p, _ in spans if s_ == max(x[0] for x in spans))
    tiers = sorted({s_ for s_, p, _ in spans if p == page}, reverse=True)

    def tier_text(size):
        seen, out = set(), []
        for s_, p, t in spans:
            if p == page and s_ == size and t not in seen:  # NCERT pages draw bold text twice
                seen.add(t)
                out.append(t)
        return clean(" ".join(out))
    title = tier_text(tiers[0])
    if (title.endswith(":") or len(title.split()) == 1) and len(tiers) > 1:
        title = title + " " + tier_text(tiers[1])[:60]
    return _fix(title)[:90]


def caption_for(rect, blocks) -> str:
    below = [(b[1] - rect.y1, clean(b[4])) for b in blocks if b[1] >= rect.y1 - 2 and b[1] - rect.y1 < 120]
    above = [(rect.y0 - b[3], clean(b[4])) for b in blocks if b[3] <= rect.y0 + 2 and rect.y0 - b[3] < 80]
    inside = [clean(b[4]) for b in blocks if rect.contains(fitz.Rect(b[:4]))]
    for _, t in sorted(below) + sorted(above):
        if FIG_RE.match(t):
            return t[:300]
    parts = [t for _, t in sorted(below)[:2]] + [t for _, t in sorted(above)[:1]] + inside[:2]
    words = " ".join(p for p in parts if p).split()
    return " ".join(words[:45])


def titles_only():
    titles = {}
    for folder, data in discover_chapters(ROOT / "data/raw").items():
        meta = GRADE_MAPPING[folder]
        for ch_num, pdf in enumerate(data["pdfs"], start=1):
            sid = f"ncert_{meta['subject'].lower()}_g{meta['grade']}_ch{ch_num}"
            with fitz.open(pdf) as doc:
                titles[sid] = {"title": chapter_title(doc), "grade": meta["grade"], "subject": meta["subject"], "chapter": ch_num}
    (ROOT / "data/chapters.json").write_text(json.dumps(titles, indent=1, ensure_ascii=False), encoding="utf-8")
    return titles


def main():
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if "--titles-only" in sys.argv:
        print([v["title"] for v in titles_only().values()])
        return
    OUT.mkdir(parents=True, exist_ok=True)
    chapters = discover_chapters(ROOT / "data/raw")
    raw, titles = [], {}
    hash_pages = Counter()
    for folder, data in chapters.items():
        meta = GRADE_MAPPING[folder]
        for ch_num, pdf in enumerate(data["pdfs"], start=1):
            sid = f"ncert_{meta['subject'].lower()}_g{meta['grade']}_ch{ch_num}"
            doc = fitz.open(pdf)
            titles[sid] = {"title": chapter_title(doc), "grade": meta["grade"], "subject": meta["subject"], "chapter": ch_num}
            for pno, page in enumerate(doc):
                parea = page.rect.width * page.rect.height
                blocks = [b for b in page.get_text("blocks") if b[6] == 0 and clean(b[4])]
                seen = set()
                for info in page.get_image_info(xrefs=True):
                    xref = info.get("xref")
                    if not xref or xref in seen:
                        continue
                    seen.add(xref)
                    r = fitz.Rect(info["bbox"])
                    if info["width"] < 64 or info["height"] < 64 or r.width * r.height < 0.015 * parea:
                        continue
                    try:
                        pix = fitz.Pixmap(doc, xref)
                        if pix.n - pix.alpha >= 4:
                            pix = fitz.Pixmap(fitz.csRGB, pix)
                        png = pix.tobytes("png")
                    except Exception:
                        continue
                    h = hashlib.md5(png).hexdigest()[:10]
                    hash_pages[h] += 1
                    raw.append(dict(source_id=sid, grade=meta["grade"], subject=meta["subject"], page=pno + 1,
                                    hash=h, png=png, caption=caption_for(r, blocks), w=pix.width, h=pix.height))
            doc.close()
            print(f"{sid}: {titles[sid]['title']!r}", flush=True)
    rows, kept = [], set()
    for f in raw:
        if hash_pages[f["hash"]] > 3 or (f["source_id"], f["hash"]) in kept or len(f["caption"].split()) < 3:
            continue
        kept.add((f["source_id"], f["hash"]))
        fid = f"{f['source_id']}_p{f['page']:03d}_{f['hash']}"
        d = OUT / f["source_id"]
        d.mkdir(exist_ok=True)
        (d / f"{fid}.png").write_bytes(f["png"])
        rows.append({k: f[k] for k in ("source_id", "grade", "subject", "page", "caption", "w", "h")}
                    | {"fig_id": fid, "path": f"data/figures/{f['source_id']}/{fid}.png"})
    with open(OUT / "figures.jsonl", "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    (ROOT / "data/chapters.json").write_text(json.dumps(titles, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"raw images {len(raw)} -> kept {len(rows)} figures; {len(titles)} chapters")


if __name__ == "__main__":
    main()
