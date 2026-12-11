"""Автономная проверка канонического shadow.json по схеме CCA 1.4.0."""
import argparse
import hashlib
import json
from pathlib import Path, PureWindowsPath

from jsonschema import Draft202012Validator

SCHEMA = Path(__file__).with_name("contracts") / "cca-1.4.0" / "shadow.schema.json"


def check(document):
    schema = json.loads(SCHEMA.read_bytes())
    errors = [f"{error.json_path}: {error.message}"
              for error in Draft202012Validator(schema).iter_errors(document)]
    if isinstance(document, dict) and document.get("version") != "1.4.0":
        errors.append("$.version: для этой команды требуется закреплённая редакция 1.4.0")
    return sorted(errors)


def check_directory(directory):
    root = directory.resolve()
    manifest = json.loads((root / "manifest.json").read_bytes())
    if not isinstance(manifest, dict) or manifest.get("format") != "ssa-digital-shadow" or manifest.get("version") != "1.4.0":
        return ["manifest.json: требуется манифест CCA 1.4.0"]
    entries = manifest.get("files")
    if not isinstance(entries, list):
        return ["manifest.json: требуется список files"]
    errors, names = [], set()
    content = hashlib.sha256()
    for entry in entries:
        name = entry.get("path") if isinstance(entry, dict) else None
        if not isinstance(name, str) or not name or PureWindowsPath(name).drive or "\\" in name or any(
                part in ("", ".", "..") or ":" in part for part in name.split("/")):
            return ["manifest.json: недопустимый путь файла"]
        key = name.casefold()
        if key in names or key == "manifest.json":
            return [f"manifest.json: повторный или служебный путь {name}"]
        names.add(key)
        path = (root / name).resolve()
        if not path.is_relative_to(root) or not path.is_file():
            errors.append(f"{name}: файл недоступен в каталоге комплекта")
            continue
        with path.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        if path.stat().st_size != entry.get("bytes") or digest != entry.get("sha256"):
            errors.append(f"{name}: размер или SHA-256 отличается от манифеста")
        content.update(f"{name}:{digest}\n".encode())
        if name == "shadow.json":
            document = json.loads(path.read_bytes())
            errors.extend(check(document))
            if isinstance(document, dict) and isinstance(document.get("project"), dict):
                if document["project"].get("code") != manifest.get("project"):
                    errors.append("shadow.json: код проекта отличается от манифеста")
    if not any(isinstance(e, dict) and e.get("path") == "shadow.json" for e in entries):
        errors.append("manifest.json: отсутствует запись shadow.json")
    if content.hexdigest() != manifest.get("content_sha256"):
        errors.append("manifest.json: content_sha256 отличается от вычисленного")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shadow", type=Path)
    args = parser.parse_args()
    try:
        errors = (check_directory(args.shadow) if args.shadow.is_dir()
                  else check(json.loads(args.shadow.read_bytes())))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    if errors:
        parser.exit(1, "\n".join(errors) + "\n")
    print("Проверка каталога и манифеста CCA 1.4.0 пройдена" if args.shadow.is_dir()
          else "shadow.json соответствует закреплённой JSON Schema CCA 1.4.0")


if __name__ == "__main__":
    main()
