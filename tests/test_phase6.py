"""Phase 6 tests: Code Snippet Manager CRUD, search, and language detection."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jcc.snippets import SnippetStore, detect_language
from jcc.storage import Store


class TestSnippets(unittest.TestCase):
    def test_detect_languages(self) -> None:
        self.assertEqual(detect_language("def foo(self):\n    return 1"), "python")
        self.assertEqual(detect_language("const x = () => console.log(1);"), "javascript")
        self.assertEqual(detect_language("SELECT id FROM users WHERE id = 1;"), "sql")
        self.assertEqual(detect_language("fn main() { println!(\"hi\"); }"), "rust")
        self.assertEqual(detect_language("#!/bin/bash\necho ok"), "bash")

    def test_crud_and_filters(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "sn.db")
            try:
                ss = SnippetStore(store.conn)
                sid = ss.create("SQL Active Users", "SELECT * FROM users WHERE active = 1;", "sql", "Database", ["pg"])
                self.assertEqual(len(ss.list_snippets(query="active", language="sql")), 1)
                ss.update(sid, title="SQL Active v2")
                self.assertEqual(ss.get(sid)["title"], "SQL Active v2")
                self.assertIn("sql", ss.list_languages())
                ss.delete(sid)
                self.assertIsNone(ss.get(sid))
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()
