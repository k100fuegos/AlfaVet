import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

from django.conf import settings  # noqa: E402
from waitress import serve  # noqa: E402

from config.wsgi import application  # noqa: E402


def main():
    host = getattr(settings, "ALFAVET_HOST", "127.0.0.1")
    port = int(getattr(settings, "ALFAVET_PORT", 8000))
    print(f"AlfaVet servidor local iniciado en http://{host}:{port}")
    serve(application, host=host, port=port, threads=6)


if __name__ == "__main__":
    main()

