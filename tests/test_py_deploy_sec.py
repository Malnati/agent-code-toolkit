import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packages/py-deploy-sec-mcp"))
from gate import Gate, Plan, Runner, LEAK_SCAN, checked_path, findings, validate_snapshot
from launch import invocation


class SecurityContract(unittest.TestCase):
    def test_paths(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "src").mkdir()
            (root / "alias").symlink_to(root / "src")
            self.assertEqual(checked_path(root, "src"), root / "src")
            for bad in ("alias", "/tmp", "../src", "src/../src", "-flag", "./src", "missing"):
                with self.subTest(bad=bad), self.assertRaises((ValueError, OSError)):
                    checked_path(root, bad)

    def test_snapshot_rejects_hooks_and_special_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "clean.py").touch()
            validate_snapshot(root)
            for name in (".git", ".gitleaksignore", ".semgrepignore"):
                bad = root / name
                bad.touch()
                with self.assertRaises(ValueError):
                    validate_snapshot(root)
                bad.unlink()
            (root / "link").symlink_to(root / "clean.py")
            with self.assertRaises(ValueError):
                validate_snapshot(root)

    def test_launcher_enforces_pinned_isolated_command(self):
        with tempfile.TemporaryDirectory() as tmp:
            mounts = [Path(tmp) / name for name in ("release", "policy", "db", "artifacts")]
            for mount in mounts:
                mount.mkdir()
            image = "registry.example/sec/gate@sha256:" + ("a" * 64)
            result = invocation(image, mounts, "verify")
            self.assertEqual(result[-2:], [image, "verify"])
            self.assertNotIn("-i", result)
            for flag in ("--network=none", "--read-only", "--cap-drop=ALL", "--pull=never"):
                self.assertIn(flag, result)
            with self.assertRaises(ValueError):
                invocation("registry.example/sec/gate:latest", mounts, "verify")
            with self.assertRaises(ValueError):
                invocation(image, mounts[:3] + mounts[:1], "verify")
            (mounts[-1] / "old.sarif").touch()
            with self.assertRaises(ValueError):
                invocation(image, mounts, "verify")

    def test_gate(self):
        plan = Plan("r1", ".", "requirements.txt", "deploy", True, False, False, True)
        gate = Gate(plan, None)
        self.assertEqual(gate.evaluate("r1", [])["verdict"], "BLOCK")
        for check in gate.required:
            gate.record(check, [{"status": "PASS"}])
        ids = [gate.receipts[k]["report_id"] for k in gate.required]
        self.assertEqual(gate.evaluate("r1", ids)["verdict"], "PASS")
        self.assertEqual(gate.evaluate("r2", ids)["verdict"], "BLOCK")
        self.assertEqual(gate.evaluate("r1", ids[:-1] + ids[:1])["verdict"], "BLOCK")
        gate.record(gate.required[0], [{"status": "ERROR"}])
        self.assertEqual(gate.evaluate("r1", ids)["verdict"], "BLOCK")

    def test_secret_report_is_reconstructed(self):
        marker = "private-marker"
        report = [{"RuleID": "fixture", "Secret": marker, "File": marker,
                   "Match": marker, "Message": marker}]
        self.assertEqual(findings("gitleaks", report), [("fixture", True)])
        for malformed in ({}, [{"Secret": "x"}]):
            with self.assertRaises((ValueError, KeyError)):
                findings("gitleaks", malformed)

    def test_scanner_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def launch(args, **kw):
                self.assertEqual(args[0], "/opt/scanners/bin/gitleaks")
                self.assertFalse(kw["shell"])
                self.assertNotIn("PYTHONPATH", kw["env"])
                report = Path(args[-1])
                marker = "private-marker"
                report.write_text(json.dumps([{"RuleID": "fixture", "Secret": marker}]))
                return 17
            runner = Runner(root, launch)
            result = runner.run("gitleaks", ["dir", "/workspace"], (0, 17), report=True)
            self.assertEqual(result["status"], "FAIL")
            sarif = (root.parent / result["artifact"]).read_text()
            self.assertNotIn("private-marker", sarif)
            self.assertEqual(json.loads(sarif)["version"], "2.1.0")
            runner.launch = lambda *a, **k: 0
            self.assertEqual(runner.run("gitleaks", [])["status"], "ERROR")

            def fails(*a, **kw):
                raise subprocess.TimeoutExpired([], 1)
            runner.launch = fails
            self.assertEqual(runner.run("gitleaks", [])["status"], "ERROR")

    def test_gitleaks_silences_only_banner_and_fails_closed_on_diagnostics(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for code, diagnostic, expected in ((0, b"", "PASS"), (17, b"", "FAIL"),
                                               (0, b"scanner diagnostic", "ERROR"), (5, b"", "ERROR")):
                def launch(args, **kw):
                    self.assertIn("--no-banner", args)
                    kw["stderr"].write(diagnostic)
                    Path(args[-1]).write_text(json.dumps([{"RuleID": "fixture"}] if code == 17 else []))
                    return code
                plan = Plan("lab", ".", "requirements.txt", "deploy", False, False, False, False)
                gate = Gate(plan, Runner(root, launch))
                self.assertEqual(gate.engines(LEAK_SCAN)[0]["status"], expected)

    def test_dependency_coverage(self):
        good = {"SchemaVersion": 2, "Results": [{"Type": "pip", "Packages": [{"Name": "x"}],
                "Vulnerabilities": [{"VulnerabilityID": "CVE-2025-1111", "Severity": "HIGH"}]}]}
        self.assertEqual(findings("trivy", good), [("CVE-2025-1111", True)])
        for bad in ({}, {"SchemaVersion": 2, "Results": []},
                    {"SchemaVersion": 2, "Results": [{"Packages": []}]}):
            with self.assertRaises((ValueError, KeyError)):
                findings("trivy", bad)


if __name__ == "__main__":
    unittest.main()
