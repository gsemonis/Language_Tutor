"""python -m langtutor.server [--host 127.0.0.1] [--port 8000]"""

import argparse
import logging

import uvicorn


def main() -> None:
    p = argparse.ArgumentParser(description="Run the Language Tutor web server.")
    p.add_argument("--host", default="127.0.0.1", help="127.0.0.1 = this machine only (default)")
    p.add_argument("--port", type=int, default=8000)
    a = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("faster_whisper").setLevel(logging.WARNING)
    uvicorn.run("langtutor.server.app:app", host=a.host, port=a.port)


if __name__ == "__main__":
    main()
