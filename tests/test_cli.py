import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class CliTests(unittest.TestCase):
    def test_analyze_and_ask_end_to_end(self):
        project = Path(__file__).resolve().parents[1]
        env = dict(os.environ)
        env["PYTHONPATH"] = str(project / "src")
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            repo = root / "shop"
            output = root / "lens-output"
            repo.mkdir()
            (repo / "api.py").write_text(
                "from pricing import quote\n\nif __name__ == '__main__':\n    print(quote())\n", encoding="utf-8"
            )
            (repo / "pricing.py").write_text("def quote():\n    return 42\n", encoding="utf-8")

            first = subprocess.run(
                [sys.executable, "-m", "codebase_lens", "analyze", str(repo), "--output", str(output), "--json"],
                cwd=str(project), env=env, text=True, capture_output=True, check=False,
            )
            second = subprocess.run(
                [sys.executable, "-m", "codebase_lens", "analyze", str(repo), "--output", str(output), "--json"],
                cwd=str(project), env=env, text=True, capture_output=True, check=False,
            )
            asked = subprocess.run(
                [sys.executable, "-m", "codebase_lens", "ask", "--index", str(output / "index.json"), "what depends on pricing"],
                cwd=str(project), env=env, text=True, capture_output=True, check=False,
            )
            artifacts_exist = all((output / name).exists() for name in (
                "index.json", "architecture.md", "migration-risk.md", "onboarding.md", "dependency-graph.mmd", "summary.json"
            ))

        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(asked.returncode, 0, asked.stderr)
        self.assertEqual(json.loads(first.stdout)["parsed"], 2)
        self.assertEqual(json.loads(second.stdout)["parsed"], 0)
        self.assertIn("api.py:1", asked.stdout)
        self.assertTrue(artifacts_exist)


if __name__ == "__main__":
    unittest.main()
