#!/usr/bin/env python3
"""Skills over MCP (extension `io.modelcontextprotocol/skills`, MCP 2026-07-28): the server ships its skills.

An agent connected to kb reads how to use kb from kb itself (`skills/list`, `skills/get`, `resources/read`
on `skill://<name>/...`), and the text changes with the server. the agent setup still installs the same
skills for clients that do not know the extension.

The skills are the folders of `skills/` next to `bin/`. A folder named `install` inside a skill holds what
the agent setup copies to a laptop (hooks); it is not part of the skill an agent reads. Without a `skills/`
folder (a package install without it) the server declares no skill extension and lists nothing.
"""
from __future__ import annotations

import hashlib
import os

EXT = "io.modelcontextprotocol/skills"
SKILLS = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills"))
SKIP_DIRS = {"install", "__pycache__"}
TTL_MS = 300_000
MIME = {".md": "text/markdown", ".txt": "text/plain", ".json": "application/json", ".py": "text/x-python",
        ".sh": "text/x-shellscript", ".yaml": "application/yaml", ".yml": "application/yaml"}


class SkillError(ValueError):
    """A bad or unknown skill URI: the caller's mistake (-32602)."""


def _frontmatter(text: str) -> dict:
    """The YAML frontmatter as a flat dict of its top-level `key: value` lines (all a skill needs here).
    Nested blocks (metadata:) are kept as their raw text so no field is lost."""
    if not text.startswith("---\n"):
        return {}
    end = text.find("\n---", 4)
    if end < 0:
        return {}
    out: dict = {}
    key = None
    for line in text[4:end].splitlines():
        if line and not line[0].isspace() and ":" in line:
            key, _, val = line.partition(":")
            key, val = key.strip(), val.strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
                val = val[1:-1]
            out[key] = val
        elif key and line.strip():
            out[key] = (out[key] + "\n" + line).lstrip("\n") if out[key] else line.strip()
    return out


def _files(name: str) -> list[str]:
    """Relative paths of the files of one skill, SKILL.md first, setup folders left out."""
    root = os.path.join(SKILLS, name)
    rels = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not d.startswith("."))
        for f in sorted(filenames):
            if f.startswith(".") or f.endswith(".pyc"):
                continue
            rels.append(os.path.relpath(os.path.join(dirpath, f), root).replace(os.sep, "/"))
    rels.sort(key=lambda r: (r != "SKILL.md", r))
    return rels


def names() -> list[str]:
    if not os.path.isdir(SKILLS):
        return []
    return sorted(d for d in os.listdir(SKILLS)
                  if not d.startswith(".") and os.path.isfile(os.path.join(SKILLS, d, "SKILL.md")))


def _entry(name: str) -> dict:
    with open(os.path.join(SKILLS, name, "SKILL.md"), encoding="utf-8") as f:
        front = _frontmatter(f.read())
    resources = []
    for rel in _files(name):
        with open(os.path.join(SKILLS, name, rel), "rb") as f:
            raw = f.read()
        resources.append({"uri": f"skill://{name}/{rel}", "digest": "sha256:" + hashlib.sha256(raw).hexdigest(),
                          "size": len(raw)})
    return {"uri": f"skill://{name}/SKILL.md", "frontmatter": front, "resources": resources}


def _resolve(uri) -> tuple[str, str]:
    """skill://<name>/<rel> -> (name, rel) of an existing skill file, else SkillError. No path escapes."""
    if not isinstance(uri, str) or not uri.startswith("skill://"):
        raise SkillError("uri must be a skill:// URI")
    name, _, rel = uri[len("skill://"):].partition("/")
    if name not in names() or rel not in _files(name):
        raise SkillError(f"unknown skill resource: {uri}")
    return name, rel


def capabilities() -> dict:
    """What `initialize` and `server/discover` add to `tools`: resources plus the extension, if any skill."""
    if not names():
        return {}
    return {"resources": {}, "extensions": {EXT: {}}}


def list_result() -> dict:
    return {"resultType": "complete", "skills": [_entry(n) for n in names()], "ttlMs": TTL_MS, "cacheScope": "public"}


def get(uri) -> dict:
    name, rel = _resolve(uri)
    if rel != "SKILL.md":
        raise SkillError("skills/get takes the URI of a SKILL.md")
    return _entry(name)


def get_result(uri) -> dict:
    return {"resultType": "complete", "skill": get(uri), "ttlMs": TTL_MS, "cacheScope": "public"}


def read_result(uri) -> dict:
    name, rel = _resolve(uri)
    with open(os.path.join(SKILLS, name, rel), encoding="utf-8") as f:
        text = f.read()
    mime = MIME.get(os.path.splitext(rel)[1], "text/plain")
    return {"resultType": "complete", "contents": [{"uri": uri, "mimeType": mime, "text": text}],
            "ttlMs": TTL_MS, "cacheScope": "public"}


def resources_list_result() -> dict:
    """The skill files as plain resources, for a client that knows resources but not the extension."""
    out = []
    for n in names():
        for rel in _files(n):
            out.append({"uri": f"skill://{n}/{rel}", "name": f"{n}/{rel}",
                        "mimeType": MIME.get(os.path.splitext(rel)[1], "text/plain")})
    return {"resources": out}


def handle(method: str, params) -> dict | None:
    """The result of a skill or resource method, None for any other method. SkillError -> -32602."""
    params = params if isinstance(params, dict) else {}
    if method == "skills/list":
        return list_result()
    if method == "skills/get":
        return get_result(params.get("uri"))
    if method == "resources/read":
        return read_result(params.get("uri"))
    if method == "resources/list":
        return resources_list_result()
    return None
