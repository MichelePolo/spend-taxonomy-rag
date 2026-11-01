"""Scarica i soli sottotitoli italiani automatici; nessun audio/video o modello ASR."""

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    folder = ROOT / "references/video"
    folder.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            "uvx",
            "--from",
            "yt-dlp==2026.10.26",
            "yt-dlp",
            "--skip-download",
            "--write-auto-subs",
            "--sub-langs",
            "it",
            "--sub-format",
            "json3",
            "--no-playlist",
            "-o",
            str(folder / "%(id)s.%(ext)s"),
            "https://www.youtube.com/watch?v=a3phbLhwR9s",
        ],
        check=True,
    )
    data = json.loads((folder / "a3phbLhwR9s.it.json3").read_text(encoding="utf-8"))
    lines = []
    for event in data.get("events", []):
        text = "".join(part.get("utf8", "") for part in event.get("segs", [])).strip()
        if text:
            seconds = event.get("tStartMs", 0) // 1000
            stamp = f"{seconds // 3600:02}:{seconds // 60 % 60:02}:{seconds % 60:02}"
            lines.append(f"[{stamp}] {text}")
    if not lines:
        raise ValueError("Sottotitoli vuoti")
    output = folder / "transcript.it.txt"
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Salvati {len(lines)} segmenti in {output}")


if __name__ == "__main__":
    main()
