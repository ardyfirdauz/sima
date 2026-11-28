"""Titik masuk Vercel (Python serverless): seluruh permintaan diteruskan ke aplikasi Flask."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sima import create_app  # noqa: E402

app = create_app()
