"""Avvio API locale su porta libera; --check verifica senza avviare il servizio."""

import argparse
import json
import os
import socket
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def bind_local(port: int) -> socket.socket:
    if not 0 <= port <= 65535:
        raise ValueError("Porta fuori intervallo 0..65535")
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        listener.bind(("127.0.0.1", port))
        listener.listen(128)
    except OSError:
        listener.close()
        raise
    return listener


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=int(os.environ.get("API_PORT", "0")))
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        with bind_local(args.port) as listener:
            port = listener.getsockname()[1]
            print(
                json.dumps({"url": f"http://127.0.0.1:{port}", "check_only": args.check}),
                flush=True,
            )
            if args.check:
                return 0
            sys.path.insert(0, str(ROOT / "src"))
            os.environ.setdefault("SPEND_DATA_DIR", str(ROOT / "data"))
            import uvicorn

            from spend_rag.api import app

            # Il socket resta riservato tra scelta della porta e avvio: nessuna race.
            uvicorn.run(app, fd=listener.fileno(), workers=1)
    except (OSError, ValueError, ImportError) as exc:
        print(
            f"Avvio non riuscito: {exc}. Nessun servizio esistente viene arrestato.",
            file=sys.stderr,
        )
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
