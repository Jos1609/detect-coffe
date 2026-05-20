"""
Punto de entrada para uso local o empaquetado en Windows.

Al ejecutarse abre el navegador automaticamente contra el servidor local.
"""

from app import run_server


if __name__ == "__main__":
    run_server(open_browser_on_start=True)
