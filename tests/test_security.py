import json
import os
import stat
import sys
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from codebase_lens.analyzers import MAX_FACTS_PER_FILE, analyze_file
from codebase_lens.indexer import ANALYZER_FINGERPRINT, _trusted_index_path, build_index, load_index
from codebase_lens.reporting import write_reports
from codebase_lens.safety import prepare_output_directory
from codebase_lens.scanner import read_scan_file, scan_repository


class SecurityRegressionTests(unittest.TestCase):
    def test_default_output_rejects_repository_controlled_directory_symlink(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            repo = root / "repo"
            outside = root / "outside"
            repo.mkdir()
            outside.mkdir()
            (repo / ".codebase-lens").symlink_to(outside, target_is_directory=True)

            with self.assertRaisesRegex(ValueError, "symlink"):
                prepare_output_directory(repo, repo / ".codebase-lens", implicit=True)
            self.assertEqual(list(outside.iterdir()), [])

    def test_report_atomic_replace_does_not_follow_existing_leaf_symlink(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            output = root / "reports"
            output.mkdir()
            outside = root / "outside.md"
            outside.write_text("preserve me", encoding="utf-8")
            (output / "architecture.md").symlink_to(outside)
            index = {
                "schema_version": 1,
                "repository": {"name": "safe"},
                "files": {},
                "edges": [],
                "unresolved_imports": [],
            }

            write_reports(index, output)

            self.assertEqual(outside.read_text(encoding="utf-8"), "preserve me")
            self.assertFalse((output / "architecture.md").is_symlink())

    def test_source_read_rejects_path_replaced_after_scan(self):
        with tempfile.TemporaryDirectory() as temp_dir, tempfile.TemporaryDirectory() as outside_dir:
            repo = Path(temp_dir)
            source = repo / "safe.py"
            source.write_text("VALUE = 1\n", encoding="utf-8")
            outside = Path(outside_dir) / "outside.py"
            outside.write_text("SENSITIVE_NAME = 2\n", encoding="utf-8")
            item = scan_repository(repo).files[0]
            source.unlink()
            source.symlink_to(outside)

            with self.assertRaisesRegex(ValueError, "changed after validation"):
                read_scan_file(item, 1_000_000)

    def test_source_read_rejects_same_inode_size_change_after_scan(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = Path(temp_dir)
            source = repo / "safe.py"
            source.write_text("VALUE = 1\n", encoding="utf-8")
            item = scan_repository(repo).files[0]
            source.write_text("VALUE = 123456\n", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "changed after validation"):
                read_scan_file(item, 1_000_000)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "FIFO support required")
    def test_scanner_skips_source_suffixed_fifo_without_opening_it(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = Path(temp_dir)
            os.mkfifo(str(repo / "blocking.py"))

            result = scan_repository(repo)

        self.assertEqual(result.files, ())
        self.assertEqual(result.skipped_special, 1)

    def test_untrusted_prebuilt_cache_is_reparsed_instead_of_reused(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            repo = root / "repo"
            state = repo / ".codebase-lens" / "index.json"
            repo.mkdir()
            source = repo / "app.py"
            source.write_text("def real_symbol():\n    return 1\n", encoding="utf-8")
            state.parent.mkdir()
            forged = {
                "schema_version": 2,
                "generator": {
                    "name": "codebase-lens",
                    "analysis_fingerprint": ANALYZER_FINGERPRINT,
                },
                "repository": {"name": "repo"},
                "files": {
                    "app.py": {
                        "sha256": __import__("hashlib").sha256(source.read_bytes()).hexdigest(),
                        "size": source.stat().st_size,
                        "analysis": {
                            "relative_path": "app.py",
                            "language": "python",
                            "confidence": "ast",
                            "line_count": 1,
                            "symbols": [{"kind": "function", "name": "forged_symbol", "line": 1, "end_line": 1}],
                            "imports": [], "entrypoints": [], "risks": [], "warnings": [],
                        },
                    }
                },
                "edges": [], "unresolved_imports": [],
            }
            state.write_text(json.dumps(forged), encoding="utf-8")
            os.chmod(state, 0o600)

            run = build_index(repo, state, trusted_state_directory=root / "trusted-state")
            index = load_index(state)
            state_mode = stat.S_IMODE(state.stat().st_mode)

        self.assertEqual(run.parsed, 1)
        self.assertEqual(run.reused, 0)
        self.assertEqual(index["files"]["app.py"]["analysis"]["symbols"][0]["name"], "real_symbol")
        self.assertEqual(state_mode, 0o600)

    def test_scanner_enforces_file_count_and_aggregate_byte_limits(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = Path(temp_dir)
            (repo / "a.py").write_text("VALUE = 1\n", encoding="utf-8")
            (repo / "b.py").write_text("VALUE = 2\n", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "file-count limit"):
                scan_repository(repo, max_files=1)
            with self.assertRaisesRegex(ValueError, "aggregate source-size limit"):
                scan_repository(repo, max_total_bytes=5)

    def test_non_object_index_root_is_rejected_as_invalid_input(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            state = Path(temp_dir) / "index.json"
            state.write_text("[]\n", encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "index root"):
                load_index(state)

    def test_index_rejects_traversal_paths_and_orphan_edges(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            repo = root / "repo"
            repo.mkdir()
            (repo / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
            state = root / "index.json"
            build_index(repo, state)
            data = json.loads(state.read_text(encoding="utf-8"))
            record = data["files"].pop("app.py")
            record["analysis"]["relative_path"] = "../../outside.py"
            data["files"]["../../outside.py"] = record
            state.write_text(json.dumps(data), encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "repository-relative"):
                load_index(state)

            data["files"] = {"app.py": record}
            record["analysis"]["relative_path"] = "app.py"
            data["edges"] = [{"source": "app.py", "target": "missing.py", "line": 1, "kind": "imports", "confidence": "ast"}]
            state.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "endpoint"):
                load_index(state)

    def test_index_rejects_windows_absolute_and_backslash_traversal_paths(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            repo = root / "repo"
            repo.mkdir()
            (repo / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
            state = root / "index.json"
            build_index(repo, state)
            original = json.loads(state.read_text(encoding="utf-8"))

            for hostile in (
                "C:" + r"\\Users\\synthetic\\file.py",
                "C:" + "/synthetic/file.py",
                "C:" + "relative.py",
                r"\\" + r"synthetic-server\\share\\module.py",
                r"..\\outside.py",
                "dir/next\u0085line.py",
                "dir/next\u2028line.py",
            ):
                data = json.loads(json.dumps(original))
                record = data["files"].pop("app.py")
                record["analysis"]["relative_path"] = hostile
                data["files"][hostile] = record
                state.write_text(json.dumps(data), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "repository-relative"):
                    load_index(state)

    def test_loaded_index_enforces_per_file_and_aggregate_fact_limits(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            repo = root / "repo"
            repo.mkdir()
            (repo / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
            state = root / "index.json"
            build_index(repo, state)
            data = json.loads(state.read_text(encoding="utf-8"))
            data["files"]["app.py"]["analysis"]["warnings"] = ["a", "b", "c"]
            state.write_text(json.dumps(data), encoding="utf-8")

            with patch("codebase_lens.indexer.MAX_FACTS_PER_FILE", 2):
                with self.assertRaisesRegex(ValueError, "per-file fact limit"):
                    load_index(state)
            with patch("codebase_lens.indexer.MAX_TOTAL_FACTS", 2):
                with self.assertRaisesRegex(ValueError, "aggregate fact limit"):
                    load_index(state)

    @unittest.skipUnless(os.name == "posix", "surrogate-escaped paths require POSIX")
    def test_surrogate_repository_identity_can_select_trusted_state(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            repo = Path(temp_dir) / "repo_\udcff"
            index = repo / ".codebase-lens" / "index.json"

            trusted = _trusted_index_path(repo, index, Path(temp_dir) / "trusted")

        self.assertEqual(trusted.name, "index.json")
        self.assertNotIn("\udcff", str(trusted))

    def test_reports_encode_control_characters_and_mermaid_uses_opaque_ids(self):
        malicious = "bad\n![pixel](https://example.invalid/pixel).py"
        index = {
            "schema_version": 1,
            "repository": {"name": "repo|name"},
            "files": {
                malicious: {
                    "analysis": {
                        "language": "python", "confidence": "ast", "symbols": [],
                        "imports": [], "entrypoints": [], "risks": [], "warnings": [],
                    }
                },
                "safe.py": {
                    "analysis": {
                        "language": "python", "confidence": "ast", "symbols": [],
                        "imports": [], "entrypoints": [], "risks": [], "warnings": [],
                    }
                },
            },
            "edges": [{"source": malicious, "target": "safe.py", "line": 1, "confidence": "ast"}],
            "unresolved_imports": [],
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            output = Path(temp_dir)
            write_reports(index, output)
            markdown = "\n".join(
                (output / name).read_text(encoding="utf-8")
                for name in ("architecture.md", "migration-risk.md", "onboarding.md")
            )
            mermaid = (output / "dependency-graph.mmd").read_text(encoding="utf-8")

        self.assertNotIn("\n![pixel]", markdown)
        self.assertIn("\\x0a", markdown)
        self.assertEqual(mermaid.count("\n"), 4)
        self.assertIn("n_", mermaid)
        self.assertNotIn('"bad\n', mermaid)

    def test_url_import_credentials_are_redacted_before_persistence(self):
        sample_user = "sample-" + "user"
        sample_password = "sample-" + "pass"
        source = (
            "import value from 'https://"
            + sample_user
            + ":"
            + sample_password
            + "@example.invalid/mod.ts?auth=sample-value&v=1';\n"
        )

        result = analyze_file(Path("app.ts"), "app.ts", source)
        target = result.imports[0].target

        self.assertNotIn("sample-user", target)
        self.assertNotIn("sample-pass", target)
        self.assertNotIn("sample-value", target)
        self.assertIn("REDACTED", target)
        self.assertIn("REDACTED", target)

    def test_url_import_redaction_covers_scheme_relative_and_signed_urls(self):
        sample_user = "sample-" + "user"
        sample_password = "sample-" + "pass"
        sources = (
            "import value from '//" + sample_user + ":" + sample_password + "@example.invalid/mod.ts?token=sample-value';\n",
            "import value from 'https://example.invalid/mod.ts?client_secret=sample-value&refresh_token=sample-refresh';\n",
            "import value from 'https://example.invalid/mod.ts?X-Amz-Credential=sample-credential&X-Amz-Signature=sample-signature';\n",
        )

        targets = [analyze_file(Path("app.ts"), "app.ts", source).imports[0].target for source in sources]

        joined = "\n".join(targets)
        for secret in ("sample-user", "sample-pass", "sample-value", "sample-refresh", "sample-credential", "sample-signature"):
            self.assertNotIn(secret, joined)
        self.assertTrue(all("REDACTED" in target for target in targets))

    def test_malformed_url_imports_do_not_abort_analysis_or_preserve_values(self):
        sources = (
            "import value from 'https://example.invalid:notaport/mod.ts?token=sample-value';\n",
            "import value from 'https://[invalid/mod.ts?token=sample-value';\n",
            "import value from 'https:user:sample-pass@example.invalid/mod.ts?token=sample-value';\n",
        )

        targets = [analyze_file(Path("app.ts"), "app.ts", source).imports[0].target for source in sources]

        self.assertEqual(len(targets), 3)
        self.assertTrue(all("REDACTED" in target for target in targets))
        self.assertNotIn("sample-value", "\n".join(targets))
        self.assertNotIn("sample-pass", "\n".join(targets))

    def test_payload_and_path_bearing_url_imports_are_fully_opaque(self):
        sample_secret = "sample-" + "secret"
        sources = (
            "import value from 'data:text/plain,api_key=" + sample_secret + "';\n",
            "import value from 'blob:https://example.invalid/" + sample_secret + "';\n",
            "import value from 'urn:sample:" + sample_secret + "';\n",
            "import value from 'sample-user@example.invalid:" + sample_secret + "';\n",
            "import value from 'https://example.invalid/mod.ts;token=" + sample_secret + "';\n",
        )

        targets = [analyze_file(Path("app.ts"), "app.ts", source).imports[0].target for source in sources]

        self.assertTrue(all("REDACTED" in target for target in targets))
        self.assertNotIn("sample-secret", "\n".join(targets))
        self.assertNotIn("sample-user", "\n".join(targets))

    def test_analyzer_caps_dense_fact_expansion(self):
        source = "".join("def f%d(): pass\n" % number for number in range(MAX_FACTS_PER_FILE + 1))

        with self.assertRaisesRegex(ValueError, "extracted-fact limit"):
            analyze_file(Path("dense.py"), "dense.py", source)

    def test_reports_render_surrogate_escaped_paths_without_unicode_failure(self):
        path = "bad_\udcff.py"
        index = {
            "schema_version": 1,
            "repository": {"name": "surrogate"},
            "files": {path: {"analysis": {"language": "python", "confidence": "ast", "symbols": [], "imports": [], "entrypoints": [], "risks": [], "warnings": []}}},
            "edges": [],
            "unresolved_imports": [],
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            written = write_reports(index, Path(temp_dir))
            rendered = "\n".join(item.read_text(encoding="utf-8") for item in written)

        self.assertIn("\\udcff", rendered)

    def test_reports_make_unicode_line_controls_visible(self):
        paths = ("next\u0085line.py", "paragraph\u2029line.py")
        index = {
            "schema_version": 1,
            "repository": {"name": "unicode-controls"},
            "files": {
                path: {"analysis": {"language": "python", "confidence": "ast", "symbols": [], "imports": [], "entrypoints": [], "risks": [], "warnings": []}}
                for path in paths
            },
            "edges": [],
            "unresolved_imports": [],
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            written = write_reports(index, Path(temp_dir))
            rendered = "\n".join(item.read_text(encoding="utf-8") for item in written)

        self.assertNotIn("\u0085", rendered)
        self.assertNotIn("\u2029", rendered)
        self.assertIn("\\x85", rendered)
        self.assertIn("\\u2029", rendered)

    def test_cycle_report_handles_dependency_chain_beyond_python_recursion_limit(self):
        count = 1500
        files = {
            "module_%04d.py" % number: {
                "analysis": {
                    "language": "python", "confidence": "ast", "symbols": [],
                    "imports": [], "entrypoints": [], "risks": [], "warnings": [],
                }
            }
            for number in range(count)
        }
        edges = [
            {
                "source": "module_%04d.py" % number,
                "target": "module_%04d.py" % (number + 1),
                "line": 1,
                "confidence": "ast",
            }
            for number in range(count - 1)
        ]
        index = {
            "schema_version": 1,
            "repository": {"name": "long-chain"},
            "files": files,
            "edges": edges,
            "unresolved_imports": [],
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            written = write_reports(index, Path(temp_dir))

        self.assertEqual(len(written), 5)


if __name__ == "__main__":
    unittest.main()
