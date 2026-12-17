"""Tiny JSON Schema checker for the subset used in state-schema.json."""
import re
def check(v, sch, root, path="$"):
    if "$ref" in sch:
        tgt = root
        for part in sch["$ref"].lstrip("#/").split("/"):
            tgt = tgt[part]
        return check(v, tgt, root, path)
    if "oneOf" in sch:
        ok = 0
        for sub in sch["oneOf"]:
            try: check(v, sub, root, path); ok += 1
            except AssertionError: pass
        assert ok == 1, (path, "oneOf", v)
    if "enum" in sch: assert v in sch["enum"], (path, v)
    if "type" in sch:
        ts = sch["type"] if isinstance(sch["type"], list) else [sch["type"]]
        def is_t(t):
            return {"integer": isinstance(v, int) and not isinstance(v, bool), "string": isinstance(v, str), "null": v is None,
                    "array": isinstance(v, list), "object": isinstance(v, dict)}[t]
        assert any(is_t(t) for t in ts), (path, "type", v)
    if isinstance(v, int) and not isinstance(v, bool):
        if "minimum" in sch: assert v >= sch["minimum"], (path, v)
        if "maximum" in sch: assert v <= sch["maximum"], (path, v)
    if isinstance(v, str) and "pattern" in sch: assert re.search(sch["pattern"], v), (path, v)
    if isinstance(v, list):
        if "minItems" in sch: assert len(v) >= sch["minItems"], path
        if "maxItems" in sch: assert len(v) <= sch["maxItems"], path
        if "items" in sch:
            for i, x in enumerate(v): check(x, sch["items"], root, f"{path}[{i}]")
    if isinstance(v, dict):
        for k in sch.get("required", []): assert k in v, (path, "missing", k)
        if sch.get("additionalProperties") is False:
            assert set(v) <= set(sch.get("properties", {})), (path, set(v) - set(sch["properties"]))
        for k, sub in sch.get("properties", {}).items():
            if k in v: check(v[k], sub, root, f"{path}.{k}")
