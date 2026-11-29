"""Rebuild the saved index with the configured EMBEDDING_MODEL. Stop the API first.

  python reindex.py          show what would change (writes nothing)
  python reindex.py --yes    back up the old files, then rebuild
"""
import sys

from app.config import get_settings
from app.errors import AppError
from app.services.embeddings import SentenceTransformerEmbedder
from app.services.vector_store import reindex


class _NameOnly:
    def __init__(self, name):
        self.name = name


def main() -> None:
    settings, confirm = get_settings(), "--yes" in sys.argv[1:]
    try:
        embedder = (SentenceTransformerEmbedder if confirm else _NameOnly)(settings.embedding_model)
        report = reindex(settings.index_dir, embedder, confirm=confirm)
    except AppError as exc:
        raise SystemExit(exc.message)
    print(report)
    if not confirm:
        print("Nothing was changed. Run 'python reindex.py --yes' to rebuild; the old files are backed up first.")


if __name__ == "__main__":
    main()
