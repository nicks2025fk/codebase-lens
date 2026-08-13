import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from codebase_lens.indexer import build_index, load_index


class IndexerTests(unittest.TestCase):
    def test_src_layout_resolves_python_package_imports_without_src_prefix(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            repo = root / "service"
            state = root / "index.json"
            package = repo / "src" / "acme" / "checkout"
            package.mkdir(parents=True)
            (package / "__init__.py").write_text("", encoding="utf-8")
            (package / "api.py").write_text(
                "from acme.checkout.pricing import quote\n", encoding="utf-8"
            )
            (package / "pricing.py").write_text(
                "def quote():\n    return 42\n", encoding="utf-8"
            )

            build_index(repo, state)
            index = load_index(state)

        self.assertEqual(
            [(edge["source"], edge["target"]) for edge in index["edges"]],
            [("src/acme/checkout/api.py", "src/acme/checkout/pricing.py")],
        )

    def test_incremental_index_reuses_unchanged_files_and_reresolves_dependencies(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            repo = root / "legacy-shop"
            state = root / "state" / "index.json"
            (repo / "shop").mkdir(parents=True)
            api = repo / "shop" / "api.py"
            pricing = repo / "shop" / "pricing.py"
            api.write_text("from shop.pricing import quote\n\ndef checkout():\n    return quote()\n", encoding="utf-8")
            pricing.write_text("def quote():\n    return 42\n", encoding="utf-8")

            first = build_index(repo, state)
            first_index = load_index(state)
            second = build_index(repo, state)
            api.write_text("from shop.pricing import quote\n\ndef checkout(cart=None):\n    return quote()\n", encoding="utf-8")
            third = build_index(repo, state)
            pricing.unlink()
            fourth = build_index(repo, state)
            final_index = load_index(state)

            serialized = state.read_text(encoding="utf-8")

        self.assertEqual((first.parsed, first.reused, first.deleted), (2, 0, 0))
        self.assertEqual((second.parsed, second.reused, second.deleted), (0, 2, 0))
        self.assertEqual((third.parsed, third.reused, third.deleted), (1, 1, 0))
        self.assertEqual((fourth.parsed, fourth.reused, fourth.deleted), (0, 1, 1))
        self.assertEqual(first_index["schema_version"], 2)
        self.assertEqual(first_index["edges"][0]["source"], "shop/api.py")
        self.assertEqual(first_index["edges"][0]["target"], "shop/pricing.py")
        self.assertEqual(first_index["edges"][0]["line"], 1)
        self.assertEqual(final_index["edges"], [])
        self.assertEqual(final_index["unresolved_imports"][0]["target"], "shop.pricing")
        self.assertNotIn(str(repo), serialized)
        self.assertNotIn("return quote()", serialized)

    def test_repository_local_output_reuses_only_external_trusted_state(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            repo = root / "repo"
            repo.mkdir()
            (repo / "app.py").write_text("def run():\n    return 1\n", encoding="utf-8")
            state = repo / ".codebase-lens" / "index.json"
            trusted = root / "trusted-state"

            first = build_index(repo, state, trusted_state_directory=trusted)
            second = build_index(repo, state, trusted_state_directory=trusted)

        self.assertEqual((first.parsed, first.reused), (1, 0))
        self.assertEqual((second.parsed, second.reused), (0, 1))

    def test_index_rejects_state_inside_source_file_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = Path(temp_dir)
            source = repo / "app.py"
            source.write_text("print('ok')\n", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "index path points to a source file"):
                build_index(repo, source)


if __name__ == "__main__":
    unittest.main()
