"""Helpers for strict structured-output schemas (every property required, no extras)."""

from typing import Any

_NESTED = ("properties", "$defs")


def to_strict(schema: dict[str, Any]) -> dict[str, Any]:
    """Turns a Pydantic JSON schema into a strict one: no titles, no `const`, closed objects."""

    def fix(node: Any) -> Any:
        if isinstance(node, list):
            return [fix(item) for item in node]
        if not isinstance(node, dict):
            return node
        out: dict[str, Any] = {}
        for key, value in node.items():
            if key == "title":
                continue
            if key in _NESTED:
                out[key] = {name: fix(sub) for name, sub in value.items()}
            elif key == "const":
                out["enum"] = [value]
            else:
                out[key] = fix(value)
        if "properties" in out:
            out["required"] = list(out["properties"])
            out["additionalProperties"] = False
        return out

    return fix(schema)  # type: ignore[no-any-return]


def check_strict(schema: dict[str, Any]) -> list[str]:
    """Returns the places where `schema` is not strict. An empty list means it is."""
    problems: list[str] = []

    def walk(node: Any, path: str) -> None:
        if isinstance(node, list):
            for i, item in enumerate(node):
                walk(item, f"{path}[{i}]")
            return
        if not isinstance(node, dict):
            return
        if "default" in node:
            problems.append(f"{path}: default is not allowed")
        if "properties" in node or node.get("type") == "object":
            props = node.get("properties", {})
            if node.get("additionalProperties") is not False:
                problems.append(f"{path}: additionalProperties must be false")
            if set(node.get("required", [])) != set(props):
                problems.append(f"{path}: required must list every property")
        for key, value in node.items():
            if key in _NESTED:
                for name, sub in value.items():
                    walk(sub, f"{path}/{key}/{name}")
            else:
                walk(value, f"{path}/{key}")

    walk(schema, "#")
    return problems
