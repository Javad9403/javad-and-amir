"""Phase 9 tests: Extension manifest permission validation & read-only built-in probes."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jcc.extensions import ExtensionRegistry, validate_manifest


class TestExtensions(unittest.TestCase):
    def test_validate_manifest_enforces_permissions(self) -> None:
        ok_m, err = validate_manifest({
            "id": "demo.safe",
            "name": "Safe Plugin",
            "version": "1.0.0",
            "description": "Reads info",
            "permissions": ["probe:readonly", "ui:card"],
        })
        self.assertIsNotNone(ok_m)
        self.assertEqual(err, "")

        bad_m, bad_err = validate_manifest({
            "id": "demo.evil",
            "name": "Evil Plugin",
            "permissions": ["filesystem:root", "*"],
        })
        self.assertIsNone(bad_m)
        self.assertIn("disallowed", bad_err.lower())

    def test_registry_loads_builtins_and_validates_external(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pdir = Path(tmp) / "my-plugin"
            pdir.mkdir()
            (pdir / "plugin.json").write_text(
                json.dumps({"id": "ext.ok", "name": "Ext OK", "permissions": ["probe:readonly"]}),
                encoding="utf-8",
            )
            reg = ExtensionRegistry(Path(tmp))
            all_exts = reg.load_all(run_probes=True)
            ids = {e.ext_id for e in all_exts}
            self.assertIn("builtin.python-envs", ids)
            self.assertIn("builtin.ai-agents", ids)
            self.assertIn("ext.ok", ids)


if __name__ == "__main__":
    unittest.main()
