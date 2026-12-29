"""Export the contract locally without exposing production documentation routes."""
import json
from pathlib import Path
from app.main import app


def export(path):
    schema = app.openapi()
    operations = [op for item in schema["paths"].values() for op in item.values()]
    if len({op["operationId"] for op in operations}) != len(operations):
        raise ValueError("Duplicate operation IDs")
    path.write_text(json.dumps(schema, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{len(operations)} operations, {len(schema['paths'])} paths")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, nargs="?", default=Path("WeMath-OpenAPI.json"))
    export(parser.parse_args().output)
