"""
Compatibilidad de arranque para la aplicacion web interna.

Uso:
  python web_python.py
"""

from app import app, run_server


if __name__ == "__main__":
    run_server(open_browser_on_start=True)
