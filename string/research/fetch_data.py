"""Fetches the datasets the research uses into data/ (which is not in git).

    uv run python fetch_data.py

MID-FiLD (MIT; github.com/pozalabs/MID-FiLD) is fetched as its authors keep it and checked
against the SHA-256 of the file the model was trained on. URMP cannot be fetched this way:
README.md says how to get it, and urmp.py takes out of it what is used.
"""

import hashlib
import urllib.request
import zipfile
from pathlib import Path

DATA = Path(__file__).parent / "data"

MIDFILD = {
    "url": "https://github.com/pozalabs/MID-FiLD/raw/main/MID-FiLD_dataset.zip",
    "sha256": "7e7e5f85a73b87c4d914733d427dc79ff644275e973a1f42cbaec98b5b85d195",
    "bytes": 5425322,
}


def fetch_midfild() -> None:
    folder = DATA / "midfild"
    archive = folder / "MID-FiLD_dataset.zip"
    folder.mkdir(parents=True, exist_ok=True)
    if not (archive.is_file() and hashlib.sha256(archive.read_bytes()).hexdigest() == MIDFILD["sha256"]):
        print(f"fetching {MIDFILD['url']} ({MIDFILD['bytes'] / 1e6:.1f} MB)")
        request = urllib.request.Request(MIDFILD["url"], headers={"User-Agent": "data-fetch/1.0"})  # says nothing of the project
        with urllib.request.urlopen(request) as answer:
            data = answer.read()
        if hashlib.sha256(data).hexdigest() != MIDFILD["sha256"]:
            raise SystemExit("what was sent is not the file the model was trained on (its SHA-256 differs): not kept")
        archive.write_bytes(data)
    if not (folder / "MID-FiLD_dataset" / "MID-FiLD_metadata.csv").is_file():
        with zipfile.ZipFile(archive) as packed:
            packed.extractall(folder, [name for name in packed.namelist() if not name.startswith("__MACOSX")])
    print(f"MID-FiLD is in {folder}")


if __name__ == "__main__":
    fetch_midfild()
