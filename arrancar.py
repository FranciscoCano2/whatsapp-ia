"""Arranque del bot: `python3 -I arrancar.py`.

Con -I Python no agrega la carpeta del script a sys.path, así que se agrega acá.
"""
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from bot.app import main  # noqa: E402

if __name__ == "__main__":
    main()
