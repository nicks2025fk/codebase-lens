import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from codebase_lens.analyzers import analyze_file
from codebase_lens.scanner import scan_repository


class AnalysisTests(unittest.TestCase):
    def test_python_analysis_has_symbols_imports_dynamic_risk_and_exact_lines(self):
        source = """from checkout.gateway import charge
import importlib

class OrderService:
    def submit(self, order):
        return charge(order)

if __name__ == \"__main__\":
    OrderService().submit({})
"""
        result = analyze_file(Path("orders.py"), "src/orders.py", source)

        self.assertEqual(result.language, "python")
        self.assertEqual(
            [(symbol.kind, symbol.name, symbol.line) for symbol in result.symbols],
            [("class", "OrderService", 4), ("method", "submit", 5)],
        )
        self.assertEqual(result.imports[0].target, "checkout.gateway")
        self.assertEqual(result.imports[0].line, 1)
        self.assertEqual(result.entrypoints[0].line, 8)
        self.assertIn("dynamic-import", [risk.kind for risk in result.risks])

    def test_typescript_analysis_is_explicitly_heuristic_and_cited(self):
        source = """import { quote } from './pricing';
export class CheckoutService {
  submit(cart: Cart) {
    return quote(cart);
  }
}
"""
        result = analyze_file(Path("checkout.ts"), "web/checkout.ts", source)

        self.assertEqual(result.language, "typescript")
        self.assertEqual(result.confidence, "heuristic")
        self.assertEqual(result.imports[0].target, "./pricing")
        self.assertEqual(result.imports[0].line, 1)
        self.assertIn(("class", "CheckoutService", 2), [
            (symbol.kind, symbol.name, symbol.line) for symbol in result.symbols
        ])

    def test_scanner_skips_external_symlinks_and_ignored_directories(self):
        with tempfile.TemporaryDirectory() as repo_dir, tempfile.TemporaryDirectory() as outside_dir:
            repo = Path(repo_dir)
            outside = Path(outside_dir) / "secret.py"
            outside.write_text("SENSITIVE = 'outside-boundary'\n", encoding="utf-8")
            (repo / "src").mkdir()
            (repo / "src" / "safe.py").write_text("VALUE = 1\n", encoding="utf-8")
            (repo / "node_modules").mkdir()
            (repo / "node_modules" / "ignored.js").write_text("export default 1\n", encoding="utf-8")
            (repo / "outside.py").symlink_to(outside)

            result = scan_repository(repo)

        self.assertEqual([item.relative_path for item in result.files], ["src/safe.py"])
        self.assertEqual(result.skipped_symlinks, 1)
        self.assertEqual(result.skipped_ignored, 1)


if __name__ == "__main__":
    unittest.main()
