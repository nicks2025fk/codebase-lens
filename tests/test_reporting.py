import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from codebase_lens.indexer import build_index, load_index
from codebase_lens.reporting import write_reports


class ReportingTests(unittest.TestCase):
    def test_reports_surface_cycles_hotspots_reading_order_and_no_absolute_paths(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            repo = root / "legacy"
            output = root / "reports"
            repo.mkdir()
            (repo / "api.py").write_text(
                "from a import run\n\nif __name__ == '__main__':\n    run()\n", encoding="utf-8"
            )
            (repo / "a.py").write_text("from b import helper\n\ndef run():\n    return helper()\n", encoding="utf-8")
            (repo / "b.py").write_text("from a import run\n\ndef helper():\n    return run\n", encoding="utf-8")
            state = root / "index.json"
            build_index(repo, state)

            written = write_reports(load_index(state), output)
            architecture = (output / "architecture.md").read_text(encoding="utf-8")
            migration = (output / "migration-risk.md").read_text(encoding="utf-8")
            onboarding = (output / "onboarding.md").read_text(encoding="utf-8")
            graph = (output / "dependency-graph.mmd").read_text(encoding="utf-8")
            summary = json.loads((output / "summary.json").read_text(encoding="utf-8"))
            all_text = "\n".join(path.read_text(encoding="utf-8") for path in written)

        self.assertEqual({path.name for path in written}, {
            "architecture.md",
            "migration-risk.md",
            "onboarding.md",
            "dependency-graph.mmd",
            "summary.json",
        })
        self.assertIn("`a.py` ↔ `b.py`", architecture)
        self.assertIn("a.py", migration)
        self.assertIn("api.py:3", onboarding)
        self.assertIn('"api.py"', graph)
        self.assertIn('"a.py"', graph)
        self.assertIn(" --> ", graph)
        self.assertEqual(summary["files"], 3)
        self.assertEqual(summary["cycles"], 1)
        self.assertNotIn(str(repo), all_text)


if __name__ == "__main__":
    unittest.main()
