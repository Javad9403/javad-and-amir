"""Phase 3 tests: Knowledge Base FTS5, Markdown parser, export/import, syntax tokenizer."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jcc.knowledge import KnowledgeBase, parse_markdown_blocks
from jcc.storage import Store
from jcc.syntax import tokenize_code


class TestKnowledgeBase(unittest.TestCase):
    def test_crud_fts5_pin_fav_export_import(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(Path(tmp) / "kb.db")
            try:
                kb = KnowledgeBase(store.conn)
                self.assertTrue(kb.fts_enabled)

                nid = kb.create_note(
                    title="FastAPI Architecture",
                    content="Use async endpoints with PostgreSQL connection pooling.\n```python\ndef hi(): return 42\n```",
                    category="Backend",
                    tags=["Python", "FastAPI"],
                    favorite=True,
                )
                found = kb.list_notes(query="PostgreSQL")
                self.assertEqual(len(found), 1)
                self.assertEqual(found[0]["id"], nid)

                kb.update_note(nid, title="FastAPI Async Design", pinned=True)
                self.assertEqual(kb.get_note(nid)["title"], "FastAPI Async Design")
                self.assertEqual(len(kb.list_notes(favorites_only=True)), 1)
                self.assertIn("Backend", kb.list_categories())
                self.assertIn("fastapi", kb.list_tags())

                # Export & non-destructive import
                json_path = Path(tmp) / "kb.json"
                kb.export_json(json_path)
                self.assertTrue(json_path.is_file())
                imported = kb.import_json(json_path)
                self.assertGreaterEqual(imported, 2)

                md_dir = Path(tmp) / "md_out"
                md_count = kb.export_markdown_dir(md_dir)
                self.assertGreaterEqual(md_count, 2)

                kb.delete_note(nid)
                self.assertIsNone(kb.get_note(nid))
            finally:
                store.close()

    def test_markdown_blocks_and_syntax_tokens(self) -> None:
        md = "# Title\n\nSome text.\n\n- Item 1\n\n```python\n# comment\ndef foo(x):\n    return 'ok'\n```\n"
        blocks = parse_markdown_blocks(md)
        kinds = [b.kind for b in blocks]
        self.assertIn("h1", kinds)
        self.assertIn("para", kinds)
        self.assertIn("bullet", kinds)
        self.assertIn("code", kinds)

        tokens = tokenize_code("def foo(): # hi\n    return 'ok' + 42", "python")
        token_kinds = {t[2] for t in tokens}
        self.assertIn("keyword", token_kinds)
        self.assertIn("comment", token_kinds)
        self.assertIn("string", token_kinds)
        self.assertIn("number", token_kinds)


if __name__ == "__main__":
    unittest.main()
