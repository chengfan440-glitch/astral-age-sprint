#!/usr/bin/env python3
"""Astral Age Sprint entrypoint (program/v1).

Runs in make.fun's sandbox (Python 3.13, standard library only, no
network). The video itself was made beforehand, on the entrant's own
machine, by make_video.py in this repository; its 8-still sheet
(keyframes.jpg, built with the exact ffmpeg commands from RULES.txt) is
what the judge sees. This program just hands that sheet in.
"""
import os
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, "entry.png")
    shutil.copyfile(os.path.join(HERE, "keyframes.jpg"), out)
    print(out)


if __name__ == "__main__":
    main()
