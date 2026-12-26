"""Offline OCR for selected scans. Extra dependencies are only needed on cache misses."""

import hashlib
import io
import json
import subprocess
from pathlib import Path
from tempfile import NamedTemporaryFile


def read_scans(data, pages, cache: Path, layout="single"):
    folder = cache / "ocr-pages" / hashlib.sha256(data).hexdigest()
    if layout == "facing":
        folder = folder / layout
    folder.mkdir(parents=True, exist_ok=True)
    missing = [page for page in pages if not (folder / f"{page}.json").exists()]
    if missing:
        from PIL import Image

        try:
            import tesserocr
        except ImportError as exc:
            raise RuntimeError(
                "Install the local OCR tools described in tools/portrait_knowledge.md"
            ) from exc
        with tesserocr.PyTessBaseAPI(
            path=str((cache / "ocr").resolve()), lang="eng"
        ) as api:
            for page in missing:
                image = subprocess.run(
                    [
                        "pdftoppm",
                        "-singlefile",
                        "-gray",
                        "-scale-to",
                        "2800",
                        "-f",
                        str(page),
                        "-",
                    ],
                    input=data,
                    check=True,
                    stdout=subprocess.PIPE,
                    timeout=45,
                )
                with Image.open(io.BytesIO(image.stdout)) as scan:
                    api.SetImage(scan)
                    w, h = scan.size
                    if layout == "facing":
                        # The Waterloo scan alternates a left and a right page, with bleed.
                        left = round(0.245 * w) if page % 2 else 0
                        api.SetRectangle(left, 0, round(0.75 * w), h)
                    body = api.GetUTF8Text()
                    score = api.MeanTextConf()
                with NamedTemporaryFile(
                    "w", encoding="utf-8", dir=folder, delete=False
                ) as out:
                    json.dump(
                        {"confidence": score, "text": body}, out, ensure_ascii=False
                    )
                Path(out.name).replace(folder / f"{page}.json")
    for page in pages:
        row = json.loads((folder / f"{page}.json").read_bytes())
        if row["confidence"] >= 80:
            yield page, row["text"]
