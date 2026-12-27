"""The recorded runs that the page may list, show and download."""
from __future__ import annotations

import re
from pathlib import Path

import cv2

FLOOR_ONLY = "overlay-floor-only.mp4"  # the part of a race without people, for the repository
FILES = ("raw.mp4", "raw-floor-only.mp4", "overlay.mp4", FLOOR_ONLY, "commands.csv", "telemetry.csv")
NAME = re.compile(r"[A-Za-z0-9_-]+")
MOST = 30


def list_runs(root: Path) -> list[dict]:
    """Newest first. Folders made by other tools have neither of these files and are left out."""
    if not root.is_dir():
        return []
    folders = [f for f in root.iterdir() if NAME.fullmatch(f.name)
               and ((f / "commands.csv").is_file() or (f / FLOOR_ONLY).is_file())]
    runs = []
    for folder in sorted(folders, key=lambda f: f.name, reverse=True)[:MOST]:
        files = {name: (folder / name).stat().st_size for name in FILES
                 if (folder / name).is_file()}
        seconds = _video_s(folder / FLOOR_ONLY) if FLOOR_ONLY in files \
            else _last_row_s(folder / "commands.csv")
        runs.append({"name": folder.name, "seconds": seconds, "files": files})
    return runs


def find_run_file(root: Path, name: str, file: str) -> Path | None:
    """Only a known file name, directly inside a folder of `root`."""
    if not NAME.fullmatch(name) or file not in FILES:
        return None
    path = (root / name / file).resolve()
    if path.parent.parent != root.resolve() or not path.is_file():
        return None
    return path


def _video_s(video: Path) -> float:
    capture = cv2.VideoCapture(str(video))
    fps, count = capture.get(cv2.CAP_PROP_FPS), capture.get(cv2.CAP_PROP_FRAME_COUNT)
    capture.release()
    return count / fps if fps > 0 else 0.0


def _last_row_s(commands: Path) -> float:
    with open(commands, "rb") as file:
        file.seek(max(0, commands.stat().st_size - 200))
        last = file.read().decode("ascii", "replace").strip().splitlines()[-1:]
    try:
        return float(last[0].split(",")[0])
    except (IndexError, ValueError):
        return 0.0
