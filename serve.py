"""
Start the Business Finder website.

    ./venv/bin/python serve.py

Then open http://127.0.0.1:8000 in your browser (it tries to open it for you).
Press Ctrl+C to stop.
"""

import threading
import webbrowser

import uvicorn

PORT = 8000

if __name__ == "__main__":
    threading.Timer(1.5, lambda: webbrowser.open(f"http://127.0.0.1:{PORT}")).start()
    uvicorn.run("web.app:app", host="127.0.0.1", port=PORT, reload=False)
