"""Build the submission ZIP without secrets, environments or local data, then check its contents.

  python build_submission.py            writes ../assessment-submission.zip (outside this folder)
"""
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TARGET = ROOT.parent / "assessment-submission.zip"
SKIP_DIRS = {".venv", "venv", "__pycache__", ".pytest_cache", ".git", ".dist", "index"}
KEY = re.compile(rb"AIza[0-9A-Za-z_\-]{30,}|AQ\.[0-9A-Za-z_\-]{30,}|sk-[A-Za-z0-9_\-]{30,}")


def wanted(path: Path) -> bool:
    parts = path.relative_to(ROOT).parts
    if SKIP_DIRS & set(parts[:-1]):
        return False
    name = path.name
    if name != ".env.example" and (name == ".env" or name.startswith(".env.") or name.endswith(".env")):
        return False
    if name == "final-checklist.md":  # personal working notes
        return False
    return not name.endswith((".log", ".pyc", ".zip"))


def secret_values() -> list[bytes]:
    """Values of key variables in local .env files, to prove they did not leak. Never printed."""
    values = []
    for env in ROOT.glob("*/.env"):
        for line in env.read_bytes().splitlines():
            name, _, value = line.partition(b"=")
            value = value.strip().strip(b"\"'")
            if name.strip().endswith(b"API_KEY") and len(value) >= 12:
                values.append(value)
    return values


def main() -> int:
    files = sorted(p for p in ROOT.rglob("*") if p.is_file() and wanted(p))
    secrets = secret_values()
    leaks = [p for p in files if KEY.search(data := p.read_bytes()) or any(s in data for s in secrets)]
    if leaks:
        print("NOT BUILT. Possible secret in:", *[str(p.relative_to(ROOT)) for p in leaks])
        return 1
    with zipfile.ZipFile(TARGET, "w", zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            archive.write(path, Path("assessment") / path.relative_to(ROOT))
    with zipfile.ZipFile(TARGET) as archive:
        names = archive.namelist()
        bad = [n for n in names if "/.venv/" in n or n.endswith("/.env") or "__pycache__" in n]
        corrupt = archive.testzip()
    print(f"built {TARGET} with {len(names)} files, {TARGET.stat().st_size // 1024} KB")
    print(f"excluded-content check: {len(bad)} .env/.venv/cache entries; corrupt entry: {corrupt}; "
          f"secrets checked: {len(secrets)} local key value(s), none found")
    placeholders = sum(p.read_text(encoding="utf-8", errors="ignore").count("[CONFIRM")
                       for p in files if p.suffix == ".md")
    if placeholders:
        print(f"WARNING: {placeholders} [CONFIRM] placeholder(s) remain. This ZIP is a draft.")
    return 1 if bad or corrupt else 0


if __name__ == "__main__":
    sys.exit(main())
