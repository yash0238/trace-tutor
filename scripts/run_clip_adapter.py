"""Train + evaluate the CLIP adapter for textbook image <-> text retrieval.

Data: data/figures/figures.jsonl (scripts/extract_figures.py) - 2.4k NCERT figures with weak
captions. Split BY CHAPTER (every 4th chapter of each grade is test), so no test figure,
caption or page is ever seen in training.

Tasks (test chapters only):
  T1 caption -> figure    Recall@1/5/10 among all test figures
  T2 figure  -> caption   Recall@1/5/10
  T3 photo   -> chapter   a figure is used as a "student photo"; the system must find its
                          chapter among all 80 chapters by matching textbook text (CLIP text
                          embeddings of every page fragment, chapter = best fragment). Hit@1/5/10.
Compares zero-shot CLIP vs CLIP + adapter, with 95% bootstrap CIs.
Writes data/figures/clip_adapter.npz, data/figures/clip_index.npz,
       data/research/clip_eval.json, reports/clip_adapter.md
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.modules["_asyncio"] = None  # Windows/Py3.13 torch+asyncio crash workaround
sys.path.insert(0, str(ROOT / "src"))
import numpy as np  # noqa: E402
import torch  # noqa: E402
from PIL import Image  # noqa: E402

from trace_tutor.figures import FIG_DIR, Adapter, clean_caption, encode_images, encode_texts  # noqa: E402


def boot(xs, n=1000, seed=0):
    xs = np.asarray(xs, dtype=float)
    rng = np.random.default_rng(seed)
    m = [xs[rng.integers(0, len(xs), len(xs))].mean() for _ in range(n)]
    return [round(100 * xs.mean(), 1), round(100 * np.percentile(m, 2.5), 1), round(100 * np.percentile(m, 97.5), 1)]


def recall(sim, ks=(1, 5, 10)):
    """sim[i, j]: query i vs item j, gold = i."""
    ranks = (sim > sim[np.arange(len(sim)), np.arange(len(sim))][:, None]).sum(1) + 1
    return {f"R@{k}": boot(ranks <= k) for k in ks}, ranks


def train_adapter(I, T, pairs, rank=32, epochs=10, lr=1e-3, wd=0.1, batch=256, seed=0):
    """Low-rank residual adapters W = U V^T (rank r) for each modality; V starts at 0, so the
    untrained adapter is exactly zero-shot CLIP. pairs = [(image_row, text_row)] into I / T."""
    torch.manual_seed(seed)
    d = I.shape[1]
    Ui, Ut = (torch.randn(d, rank) * 0.02).requires_grad_(), (torch.randn(d, rank) * 0.02).requires_grad_()
    Vi, Vt = torch.zeros(d, rank, requires_grad=True), torch.zeros(d, rank, requires_grad=True)
    logit = torch.tensor(np.log(1 / 0.07), dtype=torch.float32, requires_grad=True)
    opt = torch.optim.AdamW([Ui, Vi, Ut, Vt, logit], lr=lr, weight_decay=wd)
    I, T, P = torch.tensor(I), torch.tensor(T), torch.tensor(np.asarray(pairs))
    for _ in range(epochs):
        perm = torch.randperm(len(P))
        for s in range(0, len(P), batch):
            pb = P[perm[s:s + batch]]
            if len(pb) < 4:
                continue
            x, y = I[pb[:, 0]], T[pb[:, 1]]
            a = torch.nn.functional.normalize(x + (x @ Vi) @ Ui.T, dim=-1)
            b = torch.nn.functional.normalize(y + (y @ Vt) @ Ut.T, dim=-1)
            lg = logit.exp().clamp(max=100) * a @ b.T
            same = pb[:, 0][:, None] == pb[:, 0][None, :]  # same figure twice in a batch is not a negative
            lg = lg.masked_fill(same & ~torch.eye(len(pb), dtype=torch.bool), -1e4)
            tgt = torch.arange(len(pb))
            loss = (torch.nn.functional.cross_entropy(lg, tgt) + torch.nn.functional.cross_entropy(lg.T, tgt)) / 2
            opt.zero_grad()
            loss.backward()
            opt.step()
    Wi = (Ui @ Vi.T).detach().numpy()
    Wt = (Ut @ Vt.T).detach().numpy()
    return Wi, Wt


def main():
    t0 = time.time()
    rows = [json.loads(l) for l in (FIG_DIR / "figures.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    chapters = json.loads((ROOT / "data/chapters.json").read_text(encoding="utf-8"))
    test_ch = {sid for sid, c in chapters.items() if c["chapter"] % 4 == 0}
    print(f"{len(rows)} figures; {len(test_ch)} test chapters", flush=True)

    idx_file = FIG_DIR / "clip_index.npz"
    if idx_file.exists() and len(np.load(idx_file)["img"]) == len(rows):
        I = np.load(idx_file)["img"].astype(np.float32)
    else:
        imgs = []
        for r in rows:
            with Image.open(ROOT / r["path"]) as im:
                im = im.convert("RGB")
                im.thumbnail((448, 448))
                imgs.append(im.copy())
        I = encode_images(imgs).astype(np.float32)
        np.savez_compressed(idx_file, img=I)
    T = encode_texts([clean_caption(r["caption"]) for r in rows]).astype(np.float32)
    bundles = [json.loads(l) for l in (ROOT / "data/bundles/corpus_all.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    B = encode_texts([b["text"] for b in bundles]).astype(np.float32)
    bsid = np.array([b["source_id"] for b in bundles])
    print(f"encoded {time.time() - t0:.0f}s", flush=True)
    # text rows: captions [0, n) then page fragments [n, n + len(B))
    TT = np.concatenate([T, B])
    page_of = {}
    for j, b in enumerate(bundles):
        page_of.setdefault((b["source_id"], int(b["page"])), []).append(j)

    tr = np.array([r["source_id"] not in test_ch for r in rows])
    te = ~tr
    # hold out 15% of training chapters' figures for choosing epochs/weight decay
    rng = np.random.default_rng(0)
    tr_ix = np.where(tr)[0]
    val_ch = set(rng.choice(sorted({rows[i]["source_id"] for i in tr_ix}), 8, replace=False))
    fit = np.array([tr[i] and rows[i]["source_id"] not in val_ch for i in range(len(rows))])
    val = np.array([tr[i] and rows[i]["source_id"] in val_ch for i in range(len(rows))])
    def make_pairs(mask):
        pr = []
        for i in np.where(mask)[0]:
            pr.append((i, i))  # figure <-> its caption
            for j in page_of.get((rows[i]["source_id"], int(rows[i]["page"])), [])[:6]:
                pr.append((i, len(rows) + j))  # figure <-> text printed on its page
        return pr

    def photo_to_chapter(A, mask, ks=(1, 5, 10)):
        Bq = A.txt(B)
        hits = {k: [] for k in ks}
        for i in np.where(mask)[0]:
            s_ = Bq @ A.img(I[i:i + 1])[0]
            best_ch = {}
            for j in np.argsort(-s_)[:400]:
                best_ch.setdefault(bsid[j], s_[j])
            order = list(best_ch)
            r = order.index(rows[i]["source_id"]) + 1 if rows[i]["source_id"] in order else 99
            for k in ks:
                hits[k].append(r <= k)
        return {f"Hit@{k}": boot(v) for k, v in hits.items()}

    def val_score(A):
        c2f = recall(A.txt(T[val]) @ A.img(I[val]).T)[0]["R@10"][0]
        p2c = photo_to_chapter(A, val)["Hit@5"][0]
        return c2f + p2c, c2f, p2c

    zero_val = val_score(Adapter())
    print(f"  zero-shot: val score {zero_val}", flush=True)
    best = None
    fit_pairs = make_pairs(fit)
    for rank in (8, 32):
        for ep in (3, 8, 15):
            Wi, Wt = train_adapter(I, TT, fit_pairs, rank=rank, epochs=ep)
            sc = val_score(Adapter(Wi, Wt))
            print(f"  rank={rank} epochs={ep}: val score {sc}", flush=True)
            if best is None or sc[0] > best[0][0]:
                best = (sc, rank, ep)
    (score, rank, ep) = best
    wd = 0.1
    use_adapter = score[0] > zero_val[0]
    Wi, Wt = train_adapter(I, TT, make_pairs(tr), rank=rank, epochs=ep)
    if not use_adapter:  # adapter must beat zero-shot on validation or it is not shipped
        Wi, Wt = np.zeros_like(Wi), np.zeros_like(Wt)
    np.savez_compressed(FIG_DIR / "clip_adapter.npz", W_img=Wi, W_txt=Wt)
    ad, zs = Adapter(Wi, Wt), Adapter()


    res = {"n_figures": len(rows), "n_train": int(tr.sum()), "n_test": int(te.sum()),
           "test_chapters": len(test_ch), "chosen": {"rank": rank, "epochs": ep, "weight_decay": wd, "val_score": score,
                                                       "zero_shot_val_score": zero_val, "adapter_shipped": bool(use_adapter)}}
    for name, A in (("zero-shot CLIP", zs), ("CLIP + adapter", ad)):
        res[name] = {"caption->figure": recall(A.txt(T[te]) @ A.img(I[te]).T)[0],
                     "figure->caption": recall(A.img(I[te]) @ A.txt(T[te]).T)[0],
                     "photo->chapter (of 80)": photo_to_chapter(A, te)}
        print(name, json.dumps(res[name]), flush=True)
    res["seconds"] = round(time.time() - t0)
    (ROOT / "data/research").mkdir(parents=True, exist_ok=True)
    (ROOT / "data/research/clip_eval.json").write_text(json.dumps(res, indent=1), encoding="utf-8")

    L = ["# CLIP adapter for textbook figures", "",
         f"{res['n_figures']} NCERT figures with weak captions; split by chapter: {res['n_train']} train / "
         f"{res['n_test']} test figures ({res['test_chapters']} unseen chapters). 95% bootstrap CIs.",
         f"Adapter: low-rank residual (W = U V^T, rank {rank}) per modality, symmetric InfoNCE on figure-caption and "
         f"figure-page-text pairs; chosen on 8 held-out training chapters by caption->figure R@10 + photo->chapter Hit@5: "
         f"epochs={ep} (val {score[1]} + {score[2]} vs zero-shot {zero_val[1]} + {zero_val[2]}; shipped: {use_adapter}).", "",
         "| Task | Metric | Zero-shot CLIP | CLIP + adapter |", "|---|---|---|---|"]
    for task in ("caption->figure", "figure->caption", "photo->chapter (of 80)"):
        for m in res["zero-shot CLIP"][task]:
            z, a = res["zero-shot CLIP"][task][m], res["CLIP + adapter"][task][m]
            L.append(f"| {task} | {m} | {z[0]} [{z[1]}, {z[2]}] | {a[0]} [{a[1]}, {a[2]}] |")
    (ROOT / "reports/clip_adapter.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("done", res["seconds"], "s")


if __name__ == "__main__":
    main()
