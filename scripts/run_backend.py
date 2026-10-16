"""Local launcher entry: reload application Python files without scanning .venv."""
import argparse
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import uvicorn
from uvicorn.supervisors.statreload import StatReload


class ApplicationReload(StatReload):
    def iter_py_files(self):
        yield from ROOT.glob("*.py")
        for directory in (ROOT / "core", ROOT / "config"):
            yield from directory.rglob("*.py")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=18000)
    parser.add_argument("--reload", action="store_true")
    args = parser.parse_args()
    os.chdir(ROOT)
    config = uvicorn.Config(
        "api_server:app", host="127.0.0.1", port=args.port,
        reload=args.reload, reload_dirs=[str(ROOT / "core"), str(ROOT / "config")] if args.reload else None,
    )
    server = uvicorn.Server(config)
    if args.reload:
        ApplicationReload(config, target=server.run, sockets=[config.bind_socket()]).run()
    else:
        server.run()


if __name__ == "__main__":
    main()
