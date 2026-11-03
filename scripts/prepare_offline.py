#!/usr/bin/env python3
"""Create a private offline delivery from local images and a coherent SQLite backup.

No downloads, model imports, container starts or source mutations. Run on the
source workstation after building the images; never commit the resulting archive.
"""

import argparse
import gzip
import hashlib
import json
import shutil
import sqlite3
import subprocess
import tarfile
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODEL = "embeddinggemma-2-Q8_0.gguf"
SKIP = {".git", ".venv", "__pycache__", ".ruff_cache", ".pytest_cache", "node_modules"}
TABLES = (
    "order_lines",
    "taxonomies",
    "vector_cache",
    "runs",
    "assignments",
    "review_events",
    "node_events",
    "source_files",
    "source_rows",
    "source_orders",
    "source_imports",
    "catalogues",
    "catalog_documents",
    "catalog_entities",
    "catalog_mentions",
    "catalog_node_links",
    "catalog_fts",
)


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def command(*args: str, cwd: Path = ROOT) -> str:
    return subprocess.check_output(args, cwd=cwd, text=True).strip()


def backup_database(source: Path, target: Path) -> dict:
    source = source.resolve(strict=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.touch(exist_ok=False)
    try:
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src:
            with closing(sqlite3.connect(target)) as dst:
                src.backup(dst)
                if dst.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                    raise ValueError("Backup SQLite non integro")
                if dst.execute("PRAGMA foreign_key_check").fetchall():
                    raise ValueError("Backup SQLite con riferimenti non validi")
                existing = {row[0] for row in dst.execute("SELECT name FROM sqlite_master")}
                return {
                    "schema_version": dst.execute("PRAGMA user_version").fetchone()[0],
                    "counts": {
                        name: dst.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0]
                        for name in TABLES
                        if name in existing
                    },
                }
    except BaseException:
        target.unlink(missing_ok=True)
        raise


def allowed(path: Path) -> bool:
    return not (
        any(part in SKIP for part in path.parts)
        or (path.name.startswith(".env") and path.name != ".env.example")
        or path.name.endswith((".pyc", ".part", "-wal", "-shm", "-journal"))
    )


def copy_file(source: Path, target: Path) -> None:
    if source.is_symlink():
        raise ValueError(f"Link simbolico non ammesso nel pacchetto: {source}")
    target.parent.mkdir(parents=True, exist_ok=True)
    if source.suffix == ".sqlite3":
        backup_database(source, target)
    else:
        shutil.copy2(source, target)


def copy_tree(source: Path, target: Path, excluded: Path | None = None) -> None:
    if not source.exists():
        return
    for path in sorted(source.rglob("*")):
        if excluded is not None and path.is_relative_to(excluded):
            continue
        if allowed(path.relative_to(source)) and path.is_symlink():
            raise ValueError(f"Link simbolico non ammesso nel pacchetto: {path}")
        if path.is_file() and allowed(path.relative_to(source)):
            destination = target / path.relative_to(source)
            if not destination.exists():
                copy_file(path, destination)


def image_info(tag: str) -> dict:
    info = json.loads(command("docker", "image", "inspect", tag))[0]
    if (info["Os"], info["Architecture"]) != ("linux", "amd64"):
        raise ValueError(f"{tag}: richiesta immagine linux/amd64")
    return {"tag": tag, "id": info["Id"], "platform": "linux/amd64"}


def export_images(tags: list[str], target: Path) -> None:
    with subprocess.Popen(["docker", "image", "save", *tags], stdout=subprocess.PIPE) as proc:
        with gzip.open(target, "wb", compresslevel=1) as output:
            shutil.copyfileobj(proc.stdout, output, length=1024 * 1024)
        if proc.wait() != 0:
            raise RuntimeError("Esportazione immagini Docker fallita")


def checksum_manifest(root: Path) -> None:
    lines = []
    for path in sorted(root.rglob("*")):
        if path.is_file() and path.name != "SHA256SUMS":
            name = path.relative_to(root).as_posix()
            if "\n" in name or "\\" in name:
                raise ValueError(f"Nome non supportato nel manifesto: {name!r}")
            lines.append(f"{digest(path)}  {name}\n")
    (root / "SHA256SUMS").write_text("".join(lines), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-image", required=True)
    parser.add_argument("--embedding-image", required=True)
    parser.add_argument(
        "--name", default="spend-rag-offline-" + datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    )
    args = parser.parse_args()
    if not args.name or Path(args.name).name != args.name or args.name in {".", ".."}:
        parser.error("--name deve essere un solo nome di directory")
    if command("git", "status", "--porcelain"):
        parser.error(
            "Committare prima il codice: il pacchetto deve identificare una revisione pulita"
        )
    lock = json.loads((ROOT / "config/models.lock.json").read_text())
    if digest(ROOT / "models" / MODEL) != lock["files"][MODEL]:
        raise ValueError("Checksum dei pesi diverso dal lock")
    images = [image_info(args.api_image), image_info(args.embedding_image)]
    output_base = ROOT / "artifacts/offline"
    bundle = output_base / args.name
    archive = output_base / (args.name + ".tar.gz")
    if archive.exists():
        raise FileExistsError(archive)
    bundle.mkdir(parents=True, mode=0o700, exist_ok=False)
    incomplete = bundle / "INCOMPLETE"
    incomplete.touch()
    print(f"Preparazione: {bundle}", flush=True)
    paths = (
        subprocess.check_output(["git", "ls-files", "-z", "--recurse-submodules"], cwd=ROOT)
        .decode()
        .split("\0")
    )
    for name in paths:
        if name and allowed(Path(name)) and (ROOT / name).is_file():
            copy_file(ROOT / name, bundle / name)
    state = backup_database(ROOT / "data/orders.sqlite3", bundle / "data/orders.sqlite3")
    for dirname in ("data", "models", "official_sources", "artifacts", "references/video"):
        copy_tree(ROOT / dirname, bundle / dirname, excluded=output_base)
    shutil.copy2(ROOT / "docker/offline/compose.yaml", bundle / "compose.offline.yaml")
    shutil.copy2(ROOT / "docker/offline/offline.sh", bundle / "offline.sh")
    shutil.copy2(ROOT / "docs/offline-windows.md", bundle / "LEGGIMI-OFFLINE.md")
    (bundle / "offline.env").write_text(
        f"OFFLINE_API_IMAGE={args.api_image}\n"
        f"OFFLINE_EMBEDDING_IMAGE={args.embedding_image}\n"
        f"OFFLINE_MODEL_SHA256={lock['files'][MODEL]}\n",
        encoding="utf-8",
    )
    (bundle / "IMAGES.txt").write_text(
        "".join(f"{item['tag']} {item['id']}\n" for item in images), encoding="utf-8"
    )
    for dirname in ("incoming", "exports"):
        (bundle / dirname).mkdir()
    print("Esportazione immagini Docker...", flush=True)
    export_images([args.api_image, args.embedding_image], bundle / "images.tar.gz")
    metadata = {
        "created_at": datetime.now(UTC).isoformat(),
        "commit": command("git", "rev-parse", "HEAD"),
        "submodules": command("git", "submodule", "status"),
        "platform": "linux/amd64",
        "database": state,
        "model": lock,
        "images": images,
        "private_company_data": True,
        "excluded": [".git", ".venv", ".env locali", "cache Python", "artifacts/offline"],
    }
    (bundle / "manifest.json").write_text(
        json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    incomplete.unlink()
    checksum_manifest(bundle)
    print("Compressione pacchetto...", flush=True)
    partial = archive.with_suffix(archive.suffix + ".partial")
    with tarfile.open(partial, "w:gz", compresslevel=1) as output:
        output.add(bundle, arcname=bundle.name)
    partial.rename(archive)
    archive.with_suffix(archive.suffix + ".sha256").write_text(
        f"{digest(archive)}  {archive.name}\n", encoding="utf-8"
    )
    print(f"Pronto: {archive}\nByte: {archive.stat().st_size}", flush=True)


if __name__ == "__main__":
    main()
