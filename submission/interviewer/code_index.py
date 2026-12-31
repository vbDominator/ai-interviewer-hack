"""In-memory Tree-sitter code index. No database and no code execution.

The original regex symbol inventory remains available for the baseline interviewer;
this index adds syntax-aware definitions, lexical search, and local call paths.
"""
import os
import re

GRAMMARS = {".py": "python", ".js": "javascript", ".mjs": "javascript",
            ".ts": "typescript", ".java": "java", ".cpp": "cpp", ".cc": "cpp",
            ".hpp": "cpp", ".h": "cpp", ".c": "c", ".go": "go",
            ".rs": "rust", ".rb": "ruby"}
DEFINITIONS = {"function_definition", "class_definition", "function_declaration",
               "method_definition", "method_declaration", "function_item", "impl_item",
               "class_declaration", "function_expression", "arrow_function",
               "function_definition", "type_declaration", "method_declaration"}
CALLS = {"call", "call_expression", "method_invocation", "invocation_expression"}
WORD = re.compile(r"[A-Za-z_][A-Za-z_0-9]*")


class CodeIndex:
    def __init__(self, facts):
        self.definitions = []
        self.calls = []
        self.status = "unavailable"
        try:
            from tree_sitter_language_pack import get_parser
        except ImportError:
            return
        parsed = 0
        for path in sorted(facts.code_paths()):
            grammar = GRAMMARS.get(os.path.splitext(path)[1].lower())
            if not grammar:
                continue
            try:
                parser = get_parser(grammar)
                source = "\n".join(facts.files[path]).encode("utf-8")
                root = parser.parse(source).root_node
            except (LookupError, ValueError, TypeError):
                continue
            try:
                before_defs, before_calls = len(self.definitions), len(self.calls)
                self._walk(root, source, path, None)
                parsed += 1
            except RecursionError:
                # A deeply nested source can exceed Python's recursion limit.
                del self.definitions[before_defs:]
                del self.calls[before_calls:]
                continue
        self.status = "ready" if parsed else "no_supported_files"
        self.definitions.sort(key=lambda d: (d["path"], d["line"], d["name"]))
        self.calls.sort(key=lambda c: (c["path"], c["line"], c["name"]))

    def _walk(self, node, source, path, owner):
        current = owner
        if node.type in DEFINITIONS:
            name_node = node.child_by_field_name("name")
            if name_node is None and node.type == "arrow_function" and node.parent is not None:
                name_node = node.parent.child_by_field_name("name")
            if name_node is not None:
                name = source[name_node.start_byte:name_node.end_byte].decode("utf-8", "replace")
                if WORD.fullmatch(name):
                    current = name
                    self.definitions.append({"path": path, "name": name, "kind": node.type,
                                             "line": node.start_point.row + 1,
                                             "end_line": node.end_point.row + 1})
        if node.type in CALLS:
            target = (node.child_by_field_name("function") or node.child_by_field_name("name"))
            if target is not None:
                raw = source[target.start_byte:target.end_byte].decode("utf-8", "replace")
                names = WORD.findall(raw)
                if names:
                    self.calls.append({"path": path, "line": node.start_point.row + 1,
                                       "source": current, "name": names[-1]})
        for child in node.children:
            self._walk(child, source, path, current)

    def search(self, query, limit=10):
        terms = {w.lower() for w in WORD.findall(query)}
        if not terms:
            return []
        scored = []
        for d in self.definitions:
            name = d["name"].lower()
            score = sum(3 if term == name else 1 for term in terms if term in name or term in d["path"].lower())
            if score:
                scored.append((score, d))
        return [d for _, d in sorted(scored, key=lambda x: (-x[0], x[1]["path"], x[1]["line"]))[:limit]]

    def trace(self, name, limit=12):
        """Direct, statically named calls; dynamic dispatch cannot be resolved here."""
        return [c for c in self.calls if c["source"] == name][:limit]