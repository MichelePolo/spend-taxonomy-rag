import argparse
import json
import sys
from pathlib import Path

from spend_rag.ingestion import load_csv
from spend_rag.storage import import_lines


def main() -> int:
    parser = argparse.ArgumentParser(description="Workspace tassonomia acquisti L1-L4")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("doctor", help="Mostra le capacità senza contattare servizi")
    validate = commands.add_parser("validate-csv", help="Valida dati senza salvarli")
    validate.add_argument("path", type=Path)
    ingest = commands.add_parser("import-csv", help="Import locale, senza embedding")
    ingest.add_argument("path", type=Path)
    ingest.add_argument("--db", type=Path, default=Path("data/orders.sqlite3"))
    args = parser.parse_args()
    try:
        if args.command == "doctor":
            result = {
                "stage": "workspace",
                "inference_started": False,
                "implemented": ["csv_validation", "sqlite_import", "taxonomy_contracts"],
                "pending": ["document_extraction", "semantic_index", "l2_l3_discovery", "rag"],
            }
        else:
            lines = load_csv(args.path)
            result = {"lines": len(lines), "orders": len({line.order_id for line in lines})}
            if args.command == "import-csv":
                result["inserted"] = import_lines(args.db, lines)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError) as exc:
        print(f"Errore: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
