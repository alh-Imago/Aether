"""Word vectors from the inside of an open LLM: what the model makes of each word *in a sentence*.

    ~/aether-venv/bin/python -m examples.dump_contextual ~/Downloads/*.txt --out ctx [--model Qwen/Qwen2.5-0.5B]
        [--layers 6,12,18] [--dims 128] [--tokens 200000] [--cap 8]

Writes ctx_L6.txt.gz, ctx_L12.txt.gz ... (one file per layer, `word n1 n2 ...`, read by `ingest --vectors`).
Text goes through the model in windows of 256 pieces; for each word the hidden state at the chosen layers is averaged
over the pieces of the word and over up to --cap places it occurs. Windows are taken in random order until --tokens
pieces have been run (the budget is what sets the time; ~10-20 minutes on a plain CPU for 200000). Words that never
come up are left out (they fall to the catch-all concept). Each layer's table is then centred, scaled per number
(a few numbers in a model are huge) and cut to --dims by PCA. The first model layers are close to the plain
embedding table, which did not group words well; the middle ones are where meaning is.
"""
import argparse
import gzip
import random
import re
from bisect import bisect_right
from collections import Counter

WORD = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")
WINDOW = 256


def word_spans(text):
    """[(start, end, lower-case word)] for the words of a text, as vm.ingest.words sees them."""
    return [(m.start(), m.end(), m.group().lower()) for m in WORD.finditer(text)]


def token_spans(offsets, starts, ends):
    """For each (start, end) piece, the index of the word it lies in, or None. The piece's last character decides
    (some tokenizers fold the leading space into the piece)."""
    out = []
    for s, e in offsets:
        i = None
        if e > s:
            k = bisect_right(starts, e - 1) - 1
            if k >= 0 and e - 1 < ends[k]:
                i = k
        out.append(i)
    return out


def occurrences(piece_word):
    """{word index: [piece positions]} for one window."""
    out = {}
    for pos, w in enumerate(piece_word):
        if w is not None:
            out.setdefault(w, []).append(pos)
    return out


def reduce(words, matrix, dims):
    """Centre, scale each column to unit spread, project onto the top `dims` directions. numpy in, numpy out."""
    import numpy as np
    m = np.asarray(matrix, dtype=np.float64)
    m = m - m.mean(axis=0)
    sd = m.std(axis=0)
    sd[sd == 0] = 1.0
    m = m / sd
    dims = min(dims, min(m.shape))
    u, s, vt = np.linalg.svd(m, full_matrices=False)
    return u[:, :dims] * s[:dims]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("texts", nargs="+")
    ap.add_argument("--out", default="ctx")
    ap.add_argument("--model", default="Qwen/Qwen2.5-0.5B")
    ap.add_argument("--layers", default="6,12,18")
    ap.add_argument("--dims", type=int, default=128)
    ap.add_argument("--tokens", type=int, default=200000)
    ap.add_argument("--cap", type=int, default=8)
    ap.add_argument("--min-count", type=int, default=2)
    ap.add_argument("--batch", type=int, default=8)
    a = ap.parse_args()
    layers = [int(x) for x in a.layers.split(",")]
    import numpy as np
    import torch
    from transformers import AutoModel, AutoTokenizer
    tok = AutoTokenizer.from_pretrained(a.model)
    model = AutoModel.from_pretrained(a.model, dtype=torch.float32).eval()

    count, books = Counter(), []
    for path in a.texts:
        with open(path, errors="replace") as f:
            text = f.read()
        spans = word_spans(text)
        count.update(w for _, _, w in spans)
        enc = tok(text, add_special_tokens=False, return_offsets_mapping=True)
        starts = [s for s, _, _ in spans]
        ends = [e for _, e, _ in spans]
        piece_word = token_spans(enc["offset_mapping"], starts, ends)
        books.append((enc["input_ids"], piece_word, [w for _, _, w in spans]))
    vocab = {w for w, c in count.items() if c >= a.min_count}
    print(f"{len(vocab)} words seen {a.min_count}+ times")

    windows = [(b, s) for b, (ids, _, _) in enumerate(books) for s in range(0, len(ids) - WINDOW + 1, WINDOW)]
    random.Random(0).shuffle(windows)
    seen = Counter()
    sums = {}                                                    # word -> {layer: summed vector}
    done = 0
    batch = []
    def flush(batch):
        ids = torch.tensor([books[b][0][s:s + WINDOW] for b, s in batch])
        with torch.no_grad():
            hs = model(input_ids=ids, output_hidden_states=True).hidden_states
        for row, (b, s) in enumerate(batch):
            _, piece_word, spelled = books[b]
            for widx, positions in occurrences(piece_word[s:s + WINDOW]).items():
                w = spelled[widx]
                if w not in vocab or seen[w] >= a.cap:
                    continue
                seen[w] += 1
                acc = sums.setdefault(w, {})
                for L in layers:
                    v = hs[L][row, positions].mean(dim=0).numpy()
                    acc[L] = acc[L] + v if L in acc else v.copy()
    for b, s in windows:
        if done >= a.tokens:
            break
        piece_word = books[b][1][s:s + WINDOW]
        spelled = books[b][2]
        if not any(i is not None and spelled[i] in vocab and seen[spelled[i]] < a.cap for i in set(piece_word)):
            continue
        batch.append((b, s))
        done += WINDOW
        if len(batch) == a.batch:
            flush(batch); batch = []
            print(f"\r{done} pieces run, {len(sums)} words", end="", flush=True)
    if batch:
        flush(batch)
    print(f"\n{len(sums)} of {len(vocab)} words have a vector")
    names = sorted(sums, key=lambda w: -count[w])
    for L in layers:
        m = np.stack([sums[w][L] / seen[w] for w in names])
        r = reduce(names, m, a.dims)
        path = f"{a.out}_L{L}.txt.gz"
        with gzip.open(path, "wt", encoding="utf-8") as f:
            for w, row in zip(names, r):
                f.write(w + " " + " ".join(f"{x:.3f}" for x in row) + "\n")
        print("wrote", path)


if __name__ == "__main__":
    main()
