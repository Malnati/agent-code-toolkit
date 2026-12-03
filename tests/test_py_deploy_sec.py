import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packages/py-deploy-sec-mcp"))
from gate import Gate, Plan, Runner, checked_path, findings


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
        report = [{"RuleID": "fixture", "Secret": "private-marker", "File": "private-marker",
                   "Match": "private-marker", "Message": "private-marker"}]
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
                report.write_text(json.dumps([{"RuleID": "fixture", "Secret": "private-marker"}]))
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
