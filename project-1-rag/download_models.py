"""Fetch the embedding and reranker models once. The application itself never downloads.

  python download_models.py           download (resumes partial files), then verify
  python download_models.py --check   verify the local copies only; uses no network

If a download times out, your network is probably blocking the Hugging Face file servers.
"""
import os
import sys

CHECK_ONLY = "--check" in sys.argv[1:]
os.environ.setdefault("HF_HUB_DOWNLOAD_TIMEOUT", "60")
if CHECK_ONLY:
    os.environ["HF_HUB_OFFLINE"] = "1"       # must be set before the Hugging Face libraries are imported

MODELS = {"BAAI/bge-small-en-v1.5": "embedding",                    # default
          "sentence-transformers/all-MiniLM-L6-v2": "embedding",    # comparison in the evaluation
          "cross-encoder/ms-marco-MiniLM-L6-v2": "reranker"}        # optional


def download(repo: str) -> None:
    from huggingface_hub import snapshot_download
    snapshot_download(repo, allow_patterns=["*.json", "*.txt", "model.safetensors", "1_Pooling/*"])


def verify(repo: str, kind: str) -> str:
    """Load from the cache only and run the model once."""
    from sentence_transformers import CrossEncoder, SentenceTransformer
    if kind == "reranker":
        model = CrossEncoder(repo, device="cpu", local_files_only=True)
        good, bad = model.predict([("annual leave", "Employees get paid annual leave."),
                                   ("annual leave", "Charging takes two hours.")])
        assert good > bad, "reranker scores look wrong"
        return "scores a relevant passage higher"
    model = SentenceTransformer(repo, device="cpu", local_files_only=True)
    vector = model.encode(["verification sentence"], normalize_embeddings=True)
    return f"{vector.shape[1]} dimensions"


def main() -> int:
    failed = False
    for repo, kind in MODELS.items():
        try:
            if not CHECK_ONLY:
                download(repo)
            print("OK  ", repo, "-", verify(repo, kind))
        except Exception as exc:
            failed = True
            print("FAIL", repo, "-", type(exc).__name__, str(exc)[:200])
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
