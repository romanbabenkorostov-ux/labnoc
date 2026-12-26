"""Восстановление поставки без перезаписи рабочей базы."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess


def verify(folder, entries):
    for entry in entries:
        path = folder / entry["name"]
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != entry["sha256"]:
                raise ValueError(f"Ошибка проверки SHA-256 файла {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--sevenzip", default=shutil.which("7z") or "C:/Program Files/7-Zip/7z.exe")
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    dest = args.destination.resolve()
    if dest.exists():
        parser.error("Укажите новую папку")
    manifest = json.loads((root / "files.json").read_text("utf8"))
    verify(root, manifest["package"])
    dest.mkdir(parents=True)
    subprocess.run([args.sevenzip, "x", str(root / "runtime-data.7z.001"), f"-o{dest}", "-aos"], check=True)
    verify(dest, manifest["extracted"])
    for entry in manifest["package"]:
        name = entry["name"]
        if not name.startswith("runtime-data.7z."):
            (dest / name).parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(root / name, dest / name)
    config = {"database": str(dest / manifest["database"])}
    (dest / "workspace.json").write_text(json.dumps(config), encoding="utf8")
    print("Ready", dest / "soilcontrol.exe")


if __name__ == "__main__":
    main()