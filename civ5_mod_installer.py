# -*- coding: utf-8 -*-
"""
Civ5 Mod Archive Installer

Python 3.10+

Dependencies:
    pip install py7zr rarfile pyzipper Send2Trash tkinterdnd2 Pillow

Run:
    python civ5_mod_installer.py
"""

from civ5_ui import Civ5ModInstaller


if __name__ == "__main__":

    app = Civ5ModInstaller()

    app.mainloop()
