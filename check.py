#!/usr/bin/env python3
"""Збірка проєкту: компіляція всіх модулів, перевірка текстів на довгі тире, тести.

Запуск: python3 check.py
Код виходу 0 означає, що все пройшло. Працює і на ПК, і на Pi; залізо не потрібне.
"""
import compileall
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.abspath(__file__))
TEXT_EXT = (".py", ".md", ".toml", ".service", ".txt")
FORBIDDEN = {chr(0x2014): "em dash", chr(0x2013): "en dash"}  # правило з CLAUDE.md


def check_dashes():
    bad = []
    for dirpath, dirnames, files in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for name in files:
            if not name.endswith(TEXT_EXT):
                continue
            path = os.path.join(dirpath, name)
            with open(path, encoding="utf-8") as f:
                for n, line in enumerate(f, 1):
                    for ch, what in FORBIDDEN.items():
                        if ch in line:
                            bad.append(f"{os.path.relpath(path, ROOT)}:{n}: {what}")
    return bad


def main():
    ok = compileall.compile_dir(ROOT, quiet=1, rx=None)
    print("компіляція:", "OK" if ok else "ПОМИЛКА")
    bad = check_dashes()
    for b in bad:
        print("довге тире:", b)
    print("тире:", "OK" if not bad else f"{len(bad)} місць")
    suite = unittest.defaultTestLoader.discover(os.path.join(ROOT, "tests"), top_level_dir=ROOT)
    res = unittest.TextTestRunner(verbosity=1).run(suite)
    sys.exit(0 if ok and not bad and res.wasSuccessful() else 1)


if __name__ == "__main__":
    main()
