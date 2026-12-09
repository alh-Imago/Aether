"""Write word vectors from an open LLM's own input embeddings, in the text form `ingest --vectors` reads.

    pip install transformers torch
    python3 -m examples.dump_embeddings TEXT.txt [TEXT2.txt ...] --out llm_vectors.txt.gz [--model Qwen/Qwen2.5-0.5B]

Nothing is run through the model: only its token-embedding table is read. Each distinct word of the texts (seen at
least twice) is split into the model's pieces as it would appear mid-sentence (with a leading space) and the
pieces' embeddings are averaged. The first run downloads the model (about 1 GB for the default).
"""
import argparse
import gzip

from vm.ingest import words


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("texts", nargs="+")
    ap.add_argument("--out", default="llm_vectors.txt.gz")
    ap.add_argument("--model", default="Qwen/Qwen2.5-0.5B")
    ap.add_argument("--min-count", type=int, default=2)
    a = ap.parse_args()
    from collections import Counter
    count = Counter()
    for path in a.texts:
        with open(path, errors="replace") as f:
            count.update(words(f.read()))
    vocab = [w for w, c in count.most_common() if c >= a.min_count]
    import torch
    from transformers import AutoModel, AutoTokenizer
    tok = AutoTokenizer.from_pretrained(a.model)
    emb = AutoModel.from_pretrained(a.model, torch_dtype=torch.float32).get_input_embeddings().weight.detach()
    opener = gzip.open if a.out.endswith(".gz") else open
    with opener(a.out, "wt", encoding="utf-8") as out:
        for w in vocab:
            ids = tok(" " + w, add_special_tokens=False)["input_ids"]
            if not ids:
                continue
            v = emb[ids].mean(dim=0).tolist()
            out.write(w + " " + " ".join(f"{x:.5f}" for x in v) + "\n")
    print(f"wrote {len(vocab)} words, {emb.shape[1]} numbers each, to {a.out}")


if __name__ == "__main__":
    main()
