"""Esegue esplicitamente import, embedding, scoperta ed export del corpus locale."""

import argparse
import csv
import fcntl
import json
import os
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
for variable in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "NUMBA_NUM_THREADS"):
    os.environ.setdefault(variable, "1")

from spend_rag.discovery import DiscoveryConfig, discover  # noqa: E402
from spend_rag.repository import Repository, timestamp  # noqa: E402
from spend_rag.service import build_cache, export_csv, export_records, review_catalogue  # noqa: E402
from spend_rag.settings import Settings  # noqa: E402
from spend_rag.source_bundle import import_bundle  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--embedding-url", required=True, help="Endpoint llama.cpp locale pronto")
    parser.add_argument("--sources", type=Path, default=ROOT / "official_sources")
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "artifacts" / "corpus_run")
    parser.add_argument("--min-cluster-size", type=int, default=15)
    parser.add_argument("--l2-min-cluster-size", type=int, default=150)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    args.data_dir.mkdir(parents=True, exist_ok=True)
    settings = Settings(
        data_dir=args.data_dir.resolve(),
        embedding_url=args.embedding_url,
        enable_inference=True,
    )

    def status(stage, **details):
        payload = {"stage": stage, "updated_at": timestamp(), **details}
        temporary = args.output_dir / "status.json.tmp"
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        temporary.replace(args.output_dir / "status.json")
        print(json.dumps(payload), flush=True)

    with (args.data_dir / "corpus_pipeline.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("Pipeline già in esecuzione per questa directory dati", file=sys.stderr)
            return 2
        try:
            status("import")
            imported = import_bundle(args.sources, settings.database)
            repo = Repository(settings.database)
            cache = build_cache(settings, repo)
            for task in ("document", "clustering"):
                status("embedding", task=task)
                cache.index(task, lambda progress: status("embedding", **progress))
            status("discovery")
            run = discover(
                repo,
                cache,
                imported["baseline_version"],
                DiscoveryConfig(
                    min_cluster_size=args.min_cluster_size,
                    l2_min_cluster_size=args.l2_min_cluster_size,
                ),
            )
            output = args.output_dir / run["id"]
            output.mkdir()
            (output / "run.json").write_text(json.dumps(run, ensure_ascii=False, indent=2) + "\n")
            (output / "taxonomy.json").write_text(
                json.dumps(
                    {
                        "nodes": run["nodes"],
                        "manifest": run["manifest"],
                    },
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n"
            )
            (output / "orders.json").write_text(
                json.dumps(
                    export_records(repo, run["id"]),
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n"
            )
            (output / "orders.csv").write_text(export_csv(repo, run["id"]), newline="")
            catalogue = review_catalogue(repo, run["id"])
            (output / "review_catalogue.json").write_text(
                json.dumps(catalogue, ensure_ascii=False, indent=2) + "\n"
            )
            if catalogue:
                with (output / "review_catalogue.csv").open("w", newline="") as stream:
                    writer = csv.DictWriter(stream, fieldnames=list(catalogue[0]))
                    writer.writeheader()
                    for row in catalogue:
                        writer.writerow(
                            {**row, "examples": json.dumps(row["examples"], ensure_ascii=False)}
                        )
            (output / "review_summary.json").write_text(
                json.dumps(
                    {
                        "run_id": run["id"],
                        "levels": dict(Counter(node["level"] for node in run["nodes"])),
                        "reasons": dict(Counter(item["reason"] for item in run["assignments"])),
                        "summary": run["manifest"]["summary"],
                        "auto_approved": 0,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
                + "\n"
            )
            status(
                "complete",
                run_id=run["id"],
                output=str(output),
                summary=run["manifest"]["summary"],
                index=cache.coverage(),
            )
            return 0
        except Exception as exc:
            status(
                "failed",
                error_type=type(exc).__name__,
                error=str(exc),
                recovery="Rilanciare lo stesso comando: gli embedding completati restano in cache",
            )
            raise


if __name__ == "__main__":
    raise SystemExit(main())
