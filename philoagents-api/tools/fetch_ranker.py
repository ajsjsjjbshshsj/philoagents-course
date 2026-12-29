"""Download pinned Apache-2.0 mMARCO model files for the offline image."""

import hashlib
import shutil
import sys
import time
from http.client import HTTPException
from pathlib import Path
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src/philoagents/application/rag"))
from reranker import FILES, MODEL, REVISION  # noqa: E402


def download(directory):
    directory.mkdir(exist_ok=True, parents=True)
    for name, digest in FILES.items():
        destination = directory / Path(name).name
        for attempt in range(3):
            try:
                url = f"https://huggingface.co/{MODEL}/resolve/{REVISION}/{name}?download=true"
                with urlopen(url, timeout=100) as response, destination.open("wb") as out:
                    shutil.copyfileobj(response, out)
                with destination.open("rb") as data:
                    if hashlib.file_digest(data, "sha256").hexdigest() != digest:
                        raise OSError(f"Invalid SHA256 for {name}")
                break
            except (OSError, HTTPException):
                if attempt == 2:
                    raise
                time.sleep(2 ** attempt)


if __name__ == "__main__":
    download(Path(sys.argv[1]))
