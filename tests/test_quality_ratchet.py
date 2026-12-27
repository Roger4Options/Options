"""
AST Code-Quality Ratchet Tests (zero third-party dependencies).

Prevents silent architectural regressions in CI by enforcing strict upper bounds on:
  - Maximum function length (< 200 lines)
  - Maximum module length (< 1,000 lines)
  - Maximum cyclomatic branching per function (<= 45)
  - Functions with 10+ parameters (<= 2)
  - Broad `except Exception` handlers (<= 8, top-level boundaries only)
  - Loose `dict[str, Any]` annotations (<= 250)
  - `# type: ignore` directives (<= 1) and `TODO`/`FIXME` markers (0)
"""

from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src" / "options_lab"

_BRANCH_NODES = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.ExceptHandler,
    ast.IfExp,
    ast.Match,
    ast.comprehension,
)


def _count_branches(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    count = 1
    stack = list(ast.iter_child_nodes(fn))
    while stack:
        node = stack.pop()
        if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef | ast.ClassDef):
            continue
        if isinstance(node, _BRANCH_NODES):
            count += 1
        elif isinstance(node, ast.BoolOp):
            count += len(node.values) - 1
        stack.extend(ast.iter_child_nodes(node))
    return count


def _param_count(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    args = fn.args
    total = len(args.posonlyargs) + len(args.args) + len(args.kwonlyargs)
    if args.args and args.args[0].arg in ("self", "cls"):
        total -= 1
    return total


def _scan_source_metrics() -> dict[str, int]:
    max_module_lines = 0
    fn_over_200 = 0
    max_branches = 0
    fn_10plus_params = 0
    broad_except = 0
    dict_str_any = 0
    type_ignore = 0
    todo_fixme = 0

    for path in sorted(SRC_DIR.rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        lines = text.splitlines()
        max_module_lines = max(max_module_lines, len(lines))
        dict_str_any += len(re.findall(r"dict\[str,\s*Any\]", text))
        type_ignore += len(re.findall(r"#\s*type:\s*ignore", text))
        todo_fixme += len(re.findall(r"#.*\b(?:TODO|FIXME)\b", text))

        tree = ast.parse(text, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
                end_line = node.end_lineno or node.lineno
                fn_len = end_line - node.lineno + 1
                if fn_len > 200:
                    fn_over_200 += 1
                max_branches = max(max_branches, _count_branches(node))
                if _param_count(node) >= 10:
                    fn_10plus_params += 1
            elif isinstance(node, ast.ExceptHandler):
                if isinstance(node.type, ast.Name) and node.type.id == "Exception":
                    broad_except += 1

    return {
        "max_module_lines": max_module_lines,
        "fn_over_200": fn_over_200,
        "max_branches": max_branches,
        "fn_10plus_params": fn_10plus_params,
        "broad_except": broad_except,
        "dict_str_any": dict_str_any,
        "type_ignore": type_ignore,
        "todo_fixme": todo_fixme,
    }


class TestQualityRatchet(unittest.TestCase):
    def test_ast_quality_thresholds(self) -> None:
        m = _scan_source_metrics()
        self.assertEqual(m["fn_over_200"], 0, f"Found functions > 200 lines: {m}")
        self.assertLess(m["max_module_lines"], 1000, f"Module exceeds 1,000 lines: {m}")
        self.assertLessEqual(m["max_branches"], 45, f"Function branching exceeds ratchet (45): {m}")
        self.assertLessEqual(m["fn_10plus_params"], 2, f"Too many 10+ param functions: {m}")
        self.assertLessEqual(m["broad_except"], 8, f"Too many broad `except Exception` blocks: {m}")
        self.assertLessEqual(m["dict_str_any"], 250, f"Too many loose `dict[str, Any]` annotations: {m}")
        self.assertLessEqual(m["type_ignore"], 1, f"New `# type: ignore` introduced: {m}")
        self.assertEqual(m["todo_fixme"], 0, f"Unresolved TODO/FIXME markers found: {m}")

    def test_frontend_js_module_size_ratchet(self) -> None:
        js_root = SRC_DIR / "app" / "static"
        oversized = {
            p.relative_to(js_root).as_posix(): len(p.read_text(encoding="utf-8").splitlines())
            for p in sorted(js_root.rglob("*.js"))
            if len(p.read_text(encoding="utf-8").splitlines()) >= 850
        }
        self.assertEqual(oversized, {}, f"Frontend JS module exceeded 850-line ratchet: {oversized}")

    def test_level2_no_live_order_transmit_ratchet(self) -> None:
        """Level 2 invariant: `transmit=True` must NEVER appear anywhere in src/options_lab."""
        hits: list[str] = []
        pat = re.compile(r"\btransmit\s*=\s*True\b")
        for path in sorted(SRC_DIR.rglob("*.py")):
            if pat.search(path.read_text(encoding="utf-8")):
                hits.append(path.relative_to(SRC_DIR).as_posix())
        self.assertEqual(hits, [], f"Forbidden live order transmit=True found in: {hits}")


if __name__ == "__main__":
    unittest.main()
