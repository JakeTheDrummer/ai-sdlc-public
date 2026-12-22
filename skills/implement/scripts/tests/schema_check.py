"""A small JSON Schema validator for run.schema.json (stdlib only), plus run.sh's file layout check.

Supports exactly: $schema, $id, title, description, type (string or list), const, enum, required,
properties, additionalProperties (false), items, minimum (integers and numbers), pattern. Any other keyword raises.
"""
import json, re

KEYWORDS = {"$schema", "$id", "title", "description", "type", "const", "enum", "required",
            "properties", "additionalProperties", "items", "minimum", "pattern"}

KEY_ORDER = ["schema", "writer", "repo", "issue", "slice", "mode", "goal", "stage", "stageSince", "branch",
             "worktree", "slot", "parked", "pr", "outcome", "sessions", "updatedAt"]


def keywords_used(schema, found=None):
    """Every keyword used anywhere in the schema (property names are not keywords)."""
    found = set() if found is None else found
    if isinstance(schema, dict):
        found.update(schema)
        for name in ("properties",):
            for sub in schema.get(name, {}).values():
                keywords_used(sub, found)
        if isinstance(schema.get("items"), dict):
            keywords_used(schema["items"], found)
    return found


def _is(value, t):
    if t == "null": return value is None
    if t == "boolean": return isinstance(value, bool)
    if t == "integer": return isinstance(value, int) and not isinstance(value, bool)
    if t == "number": return isinstance(value, (int, float)) and not isinstance(value, bool)
    if t == "string": return isinstance(value, str)
    if t == "array": return isinstance(value, list)
    if t == "object": return isinstance(value, dict)
    raise ValueError(f"unsupported type {t}")


def validate(instance, schema, path="$"):
    unknown = set(schema) - KEYWORDS
    if unknown:
        raise ValueError(f"unsupported schema keyword(s) at {path}: {sorted(unknown)}")
    errors = []
    if "const" in schema and (instance != schema["const"] or type(instance) is not type(schema["const"])):
        errors.append(f"{path}: must be {schema['const']!r}")
    if "enum" in schema and not any(instance == e and type(instance) is type(e) for e in schema["enum"]):
        errors.append(f"{path}: {instance!r} not in {schema['enum']}")
    if "type" in schema:
        types = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_is(instance, t) for t in types):
            errors.append(f"{path}: {instance!r} is not {types}")
            return errors
    if isinstance(instance, str) and "pattern" in schema and not re.search(schema["pattern"], instance):
        errors.append(f"{path}: {instance!r} does not match {schema['pattern']}")
    if _is(instance, "number") and "minimum" in schema and instance < schema["minimum"]:
        errors.append(f"{path}: {instance} < {schema['minimum']}")
    if isinstance(instance, dict):
        props = schema.get("properties", {})
        for k in schema.get("required", []):
            if k not in instance: errors.append(f"{path}: missing {k}")
        if schema.get("additionalProperties") is False:
            for k in instance:
                if k not in props: errors.append(f"{path}: unexpected {k}")
        for k, v in instance.items():
            if k in props: errors += validate(v, props[k], f"{path}.{k}")
    if isinstance(instance, list) and "items" in schema:
        for i, v in enumerate(instance):
            errors += validate(v, schema["items"], f"{path}[{i}]")
    return errors


TOP = re.compile(r'^  "([A-Za-z]+)": (.*?),?$')


def layout_ok(text):
    """True when the text follows run.sh's layout: one top-level key per line in schema order,
    nested objects on that line, one session per line inside "sessions": [ ... ]."""
    if not text.endswith("\n") or "\r" in text: return False
    lines = text.split("\n")[:-1]
    if len(lines) < 3 or lines[0] != "{" or lines[-1] != "}": return False
    keys, i, body = [], 1, lines[:-1]
    while i < len(body):
        m = TOP.match(body[i])
        if not m: return False
        key, rest = m.group(1), m.group(2)
        keys.append(key)
        last = i == len(body) - 1
        if key == "sessions" and rest == "[":
            j = i + 1
            items = []
            while j < len(body) and body[j] not in ("  ],",):
                items.append(body[j]); j += 1
            if j >= len(body) or not items: return False
            for k, item in enumerate(items):
                if not item.startswith("    {") : return False
                if (k < len(items) - 1) != item.endswith(","): return False
                try: json.loads(item.strip().rstrip(","))
                except ValueError: return False
            i = j + 1
            continue
        if key == "sessions" and rest != "[]": return False
        line = body[i]
        if last == line.endswith(","): return False  # every line but the last ends with a comma
        try: json.loads(rest)
        except ValueError: return False
        i += 1
    return keys == KEY_ORDER
