"""Start the application and open it in the browser."""

import argparse
import sys
import threading
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-browser", action="store_true", help="do not open a browser")
    options = parser.parse_args()

    try:
        import cv2  # noqa: F401
        import fastapi  # noqa: F401
        import multipart  # noqa: F401
        import PIL  # noqa: F401
        import uvicorn
    except ImportError as error:
        sys.exit(
            f"Missing package: {error.name}\n"
            "Install the requirements first:\n"
            "    pip install -r backend/requirements.txt"
        )

    if not (ROOT / "backend/app/static/index.html").is_file():
        print("The interface is not built yet. Run 'npm install' and 'npm run build' in frontend.")

    sys.path.insert(0, str(ROOT / "backend"))
    from app import catalog

    catalog.update()

    address = f"http://{options.host}:{options.port}"
    print(f"Open {address} in a browser. Press Ctrl+C to stop.")
    if not options.no_browser:
        threading.Timer(1.5, webbrowser.open, [address]).start()
    uvicorn.run(
        "app.main:app",
        host=options.host,
        port=options.port,
        log_level="warning",
    )


if __name__ == "__main__":
    main()
