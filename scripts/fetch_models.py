"""Mostra il piano; scarica pesi soltanto passando --download (da usare in futuro)."""

import argparse
import hashlib
import json
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def checksum(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true")
    parser.add_argument(
        "--multimodal", action="store_true", help="Include il proiettore multimodale"
    )
    args = parser.parse_args()
    lock = json.loads((ROOT / "config/models.lock.json").read_text())
    for name, expected in lock["files"].items():
        if name.startswith("mmproj-") and not args.multimodal:
            continue
        url = f"https://huggingface.co/{lock['gguf_repository']}/resolve/{lock['revision']}/{name}"
        target = ROOT / "models" / name
        print(f"{name}\n  {url}\n  sha256={expected}")
        if not args.download:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and checksum(target) == expected:
            print("  Già verificato")
            continue
        part = target.with_suffix(target.suffix + ".part")
        try:
            with urllib.request.urlopen(url, timeout=120) as response, part.open("wb") as out:
                while chunk := response.read(1024 * 1024):
                    out.write(chunk)
            if checksum(part) != expected:
                raise ValueError(f"Checksum errato: {name}")
            part.replace(target)
        finally:
            part.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
