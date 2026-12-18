"""RAGnarök entry point: the LaneSure claims assistant. `python app/app.py` starts POST /ask on PORT (default 8000).

The service code lives in the `lanesure` package next to this file. The kit's starter service is in git history
(it never checked who was asking and never declined, so it was replaced rather than extended).

Run (from the repository folder):
       pip install -r app/requirements.txt
       cp app/.env.example app/.env        then add your settings (never commit it)
       python app/app.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import uvicorn  # noqa: E402

from lanesure.api import create_app  # noqa: E402
from lanesure.settings import load_settings  # noqa: E402

settings = load_settings()
app = create_app(settings=settings)

if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=settings.port, access_log=False)  # access logs would carry URLs
