from typing import Any


def prefix_query_fields(condition: dict[str, Any], prefix: str) -> dict[str, Any]:
    prefixed: dict[str, Any] = {}
    for key, value in condition.items():
        if key in {"$or", "$and", "$nor"} and isinstance(value, list):
            prefixed[key] = [
                prefix_query_fields(item, prefix) if isinstance(item, dict) else item
                for item in value
            ]
        elif key.startswith("$"):
            prefixed[key] = value
        else:
            prefixed[f"{prefix}.{key}"] = value
    return prefixed
