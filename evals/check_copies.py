#!/usr/bin/env python3
"""Read-only copy audit; Python 3.9+, standard library only.

This intentionally parses only the scalar/block mappings used by skill metadata,
not arbitrary YAML. Malformed or unsupported metadata fails closed.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re


def scalar(value):
    value = value.strip()
    if value.startswith('"'):
        return json.loads(value)
    if value.startswith("'") and value.endswith("'"):
        return value[1:-1].replace("''", "'")
    value = re.split(r"\s+#", value, maxsplit=1)[0].strip()
    if not value or value[0] in "[{}&*!>|'":
        raise ValueError("unsupported or empty metadata scalar")
    return value


def field(lines, key, indent=0):
    prefix = " " * indent + key + ":"
    hits = [i for i, line in enumerate(lines) if line.startswith(prefix)]
    if len(hits) != 1:
        raise ValueError("expected exactly one " + key)
    i = hits[0]
    value = lines[i][len(prefix):].strip()
    if re.fullmatch(r"[>|][+-]?", value):
        block = []
        for line in lines[i + 1:]:
            if line.strip() and len(line) - len(line.lstrip()) <= indent:
                break
            block.append(line.strip())
        return (" " if value[0] == ">" else "\n").join(block).strip()
    return scalar(value)


def mapping(lines, key):
    """Return children of one top-level mapping, excluding adjacent mappings."""
    start = [i for i, line in enumerate(lines) if line == key + ":"]
    if len(start) != 1:
        raise ValueError("expected exactly one " + key + " mapping")
    children = []
    for line in lines[start[0] + 1:]:
        if line.strip() and not line.startswith(" "):
            break
        children.append(line)
    return children


def inspect(path, require_yaml=False):
    path = Path(path).expanduser().absolute()
    row = {"path": str(path), "realpath": str(path.resolve()), "is_symlink": path.is_symlink(),
           "version": None, "skill_sha256": None, "manual_only": None,
           "allow_implicit_invocation": "absent", "warnings": [], "errors": []}
    try:
        data = (path / "SKILL.md").read_bytes()
        row["skill_sha256"] = hashlib.sha256(data).hexdigest()
        lines = data.decode("utf-8").splitlines()
        if not lines or lines[0] != "---":
            raise ValueError("missing frontmatter")
        lines = lines[1:lines.index("---", 1)]
        row["version"] = field(mapping(lines, "metadata"), "version", 2)
        description = field(lines, "description")
        row["manual_only"] = bool(re.search(r"Manual-only|仅手动", description, re.I))
        if row["manual_only"]:
            row["errors"].append("description is manual-only")
        yaml = path / "agents" / "openai.yaml"
        if not yaml.exists():
            row["errors" if require_yaml else "warnings"].append("agents/openai.yaml absent")
        else:
            value = field(mapping(yaml.read_text(encoding="utf-8").splitlines(), "policy"),
                          "allow_implicit_invocation", 2)
            if value not in ("true", "false"):
                raise ValueError("allow_implicit_invocation must be true or false")
            row["allow_implicit_invocation"] = value == "true"
    except (OSError, ValueError, UnicodeError) as exc:
        row["errors"].append(str(exc))
    return row


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True)
    parser.add_argument("--require-openai-yaml", action="store_true")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("copies", nargs="+")
    args = parser.parse_args(argv)
    source, *copies = [inspect(p, args.require_openai_yaml) for p in [args.source, *args.copies]]
    for row in copies:
        for key in ("version", "skill_sha256"):
            if row[key] != source[key]:
                row["errors"].append(key + " differs from source")
        if row["allow_implicit_invocation"] != "absent" and row["allow_implicit_invocation"] != source["allow_implicit_invocation"]:
            row["errors"].append("allow_implicit_invocation differs from source")
    report = {"source": source, "copies": copies, "ok": not any(r["errors"] for r in [source, *copies])}
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for label, row in [("source", source), *[("copy", r) for r in copies]]:
            print(label + ": " + row["path"] + (" -> " + row["realpath"] if row["is_symlink"] else ""))
            print("  version={version} SKILL.md SHA-256={skill_sha256} manual_only={manual_only} allow_implicit_invocation={allow_implicit_invocation}".format(**row))
            for kind in ("warnings", "errors"):
                for message in row[kind]:
                    print("  " + kind + ": " + message)
        print("PASS" if report["ok"] else "FAIL")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
