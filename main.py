#!/usr/bin/env python3
"""Astral Age Sprint entrypoint.

Copies the sheet of stills from this entry's own video (keyframes.jpg,
made by make_video.py in this repository) to /output/entry.png and prints
that path. Standard library only.
"""
import os
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    src = os.path.join(HERE, "keyframes.jpg")
    outdir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    os.makedirs(outdir, exist_ok=True)
    out = os.path.join(outdir, "entry.png")
    shutil.copyfile(src, out)
    print(out)


if __name__ == "__main__":
    main()
