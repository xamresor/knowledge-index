"""Skills over MCP (extension `io.modelcontextprotocol/skills`): the server ships the `kb` skill itself.

An agent connected to kb gets the instructions for using it from the server, and they change with the server,
instead of a skill installed apart by the agent setup. Both transports answer the same: kb-mcp (stdio) and
mcp_rpc (kb-http, kb-api)."""
from __future__ import annotations

import hashlib
import importlib.machinery
import importlib.util
import os
import unittest

from _kbtest import BIN

import mcp_rpc
import mcp_skills

_loader = importlib.machinery.SourceFileLoader("kb_mcp_skills_test", os.path.join(BIN, "kb-mcp"))
kb_mcp = importlib.util.module_from_spec(importlib.util.spec_from_loader(_loader.name, _loader))
_loader.exec_module(kb_mcp)
SKILLS = os.path.abspath(os.path.join(BIN, "..", "skills"))
EXT = "io.modelcontextprotocol/skills"


def rpc_http(method: str, params: dict | None = None) -> dict:
    msg = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params is not None:
        msg["params"] = params
    return mcp_rpc.handle_message(msg, call=lambda n, a: "", instructions=lambda: "")


def rpc_stdio(method: str, params: dict | None = None) -> dict:
    msg = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params is not None:
        msg["params"] = params
    return kb_mcp.handle(msg)


class SkillsOverMcp(unittest.TestCase):
    def both(self, method, params=None):
        return [("http", rpc_http(method, params)), ("stdio", rpc_stdio(method, params))]

    def test_initialize_declares_resources_and_the_extension(self):
        kb_mcp.kb_core.warm_qmd = lambda: None   # no embedding model in a unit test
        for name, ans in self.both("initialize", {"protocolVersion": "2025-06-18"}):
            caps = ans["result"]["capabilities"]
            self.assertIn("tools", caps, name)
            self.assertIn("resources", caps, name)
            self.assertIn(EXT, caps["extensions"], name)

    def test_server_discover_gives_the_same_capabilities(self):
        for name, ans in self.both("server/discover"):
            caps = ans["result"]["capabilities"]
            self.assertIn(EXT, caps["extensions"], name)
            self.assertIn("2026-07-28", ans["result"]["supportedVersions"], name)

    def test_list_has_the_ki_skill_with_a_true_manifest(self):
        for name, ans in self.both("skills/list"):
            res = ans["result"]
            self.assertEqual(res["resultType"], "complete", name)
            kb = next(s for s in res["skills"] if s["frontmatter"]["name"] == "kb")
            self.assertEqual(kb["uri"], "skill://kb/SKILL.md", name)
            self.assertTrue(kb["frontmatter"]["description"], name)
            files = {r["uri"]: r for r in kb["resources"]}
            self.assertIn("skill://kb/SKILL.md", files, name)
            with open(os.path.join(SKILLS, "kb", "SKILL.md"), "rb") as f:
                raw = f.read()
            self.assertEqual(files["skill://kb/SKILL.md"]["digest"], "sha256:" + hashlib.sha256(raw).hexdigest())
            self.assertEqual(files["skill://kb/SKILL.md"]["size"], len(raw))

    def test_setup_files_are_not_skill_files(self):
        # skills/kb/install holds the hooks that the agent setup copies to a laptop; an agent gets no use of them
        kb = mcp_skills.get("skill://kb/SKILL.md")
        self.assertFalse([r for r in kb["resources"] if "/install/" in r["uri"]])

    def test_get_and_read_return_the_file(self):
        for name, ans in self.both("skills/get", {"uri": "skill://kb/SKILL.md"}):
            self.assertEqual(ans["result"]["skill"]["frontmatter"]["name"], "kb", name)
        for name, ans in self.both("resources/read", {"uri": "skill://kb/SKILL.md"}):
            c = ans["result"]["contents"][0]
            self.assertEqual(c["mimeType"], "text/markdown", name)
            self.assertTrue(c["text"].startswith("---\nname: kb\n"), name)

    def test_resources_list_names_the_skill_files_for_older_clients(self):
        for name, ans in self.both("resources/list"):
            uris = [r["uri"] for r in ans["result"]["resources"]]
            self.assertIn("skill://kb/SKILL.md", uris, name)

    def test_unknown_or_escaping_uri_is_an_invalid_params_error(self):
        for uri in ("skill://nope/SKILL.md", "skill://kb/../../bin/ki_core.py", "file:///etc/passwd", "", 5):
            for name, ans in self.both("resources/read", {"uri": uri}):
                self.assertEqual(ans["error"]["code"], -32602, (name, uri))
            for name, ans in self.both("skills/get", {"uri": uri}):
                self.assertEqual(ans["error"]["code"], -32602, (name, uri))


if __name__ == "__main__":
    unittest.main()
