"""Автономная проверка канонического shadow.json по схеме CCA 1.4.0."""
import argparse
import json
from pathlib import Path

from jsonschema import Draft202012Validator

SCHEMA = Path(__file__).with_name("contracts") / "cca-1.4.0" / "shadow.schema.json"


def check(document):
    schema = json.loads(SCHEMA.read_bytes())
    errors = [f"{error.json_path}: {error.message}"
              for error in Draft202012Validator(schema).iter_errors(document)]
    if isinstance(document, dict) and document.get("version") != "1.4.0":
        errors.append("$.version: для этой команды требуется закреплённая редакция 1.4.0")
    return sorted(errors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("shadow", type=Path)
    args = parser.parse_args()
    try:
        errors = check(json.loads(args.shadow.read_bytes()))
    except (OSError, ValueError) as exc:
        parser.exit(1, f"{exc}\n")
    if errors:
        parser.exit(1, "\n".join(errors) + "\n")
    print("shadow.json соответствует закреплённой JSON Schema CCA 1.4.0")


if __name__ == "__main__":
    main()
