"""`python -m app` serves the API and the built website on this computer only."""
import logging

import uvicorn

from .main import create
from .settings import settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)  # its lines would list looked-up usernames
uvicorn.run(create(), host="127.0.0.1", port=settings().port, access_log=False, timeout_graceful_shutdown=3)
