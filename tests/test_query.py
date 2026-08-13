import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from codebase_lens.indexer import build_index, load_index
from codebase_lens.query import answer


class QueryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        root = Path(self.temp.name)
        repo = root / "legacy-shop"
        (repo / "shop").mkdir(parents=True)
        (repo / "shop" / "api.py").write_text(
            "from shop.pricing import quote\n\ndef checkout(cart):\n    return quote(cart)\n\nif __name__ == '__main__':\n    checkout({})\n",
            encoding="utf-8",
        )
        (repo / "shop" / "pricing.py").write_text(
            "from shop.tax import tax\n\ndef quote(cart):\n    return tax(cart)\n",
            encoding="utf-8",
        )
        (repo / "shop" / "tax.py").write_text("def tax(cart):\n    return 1\n", encoding="utf-8")
        state = root / "index.json"
        build_index(repo, state)
        self.index = load_index(state)

    def tearDown(self):
        self.temp.cleanup()

    def test_dependents_answer_is_grounded_in_import_line(self):
        result = answer(self.index, "what depends on pricing?")

        self.assertEqual(result.intent, "dependents")
        self.assertIn("shop/api.py", result.markdown)
        self.assertIn("[shop/api.py:1](shop/api.py#L1)", result.markdown)
        self.assertEqual(result.citations[0].path, "shop/api.py")
        self.assertEqual(result.citations[0].line, 1)

    def test_explain_matches_symbol_and_lists_dependency_evidence(self):
        result = answer(self.index, "explain checkout")

        self.assertEqual(result.intent, "explain")
        self.assertIn("shop/api.py", result.markdown)
        self.assertIn("checkout", result.markdown)
        self.assertIn("shop/pricing.py", result.markdown)
        self.assertTrue(all(citation.path and citation.line > 0 for citation in result.citations))

    def test_entrypoints_and_migration_risk_are_bounded_intents(self):
        entrypoints = answer(self.index, "show entrypoints")
        risk = answer(self.index, "migration risk pricing")

        self.assertEqual(entrypoints.intent, "entrypoints")
        self.assertIn("shop/api.py:6", entrypoints.markdown)
        self.assertEqual(risk.intent, "migration-risk")
        self.assertIn("1 direct dependent", risk.markdown)
        self.assertIn("1 direct dependency", risk.markdown)

    def test_unknown_question_fails_closed_with_supported_intents(self):
        result = answer(self.index, "write the checkout feature for me")

        self.assertEqual(result.intent, "unsupported")
        self.assertEqual(result.citations, ())
        self.assertIn("Supported questions", result.markdown)


if __name__ == "__main__":
    unittest.main()
