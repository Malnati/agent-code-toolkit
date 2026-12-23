"""Ubuntu publication must fail closed on stale evidence and refused checks."""
import json
import os
import subprocess
import unittest
from unittest.mock import patch

import publish_ubuntu as p

HEAD, BASE, TREE, MERGE = ("a" * 40, "b" * 40, "c" * 40, "d" * 40)


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        self.pr = {
            "state": "open", "mergeable": True, "merge_commit_sha": MERGE,
            "base": {"ref": "main", "sha": BASE, "repo": {"full_name": p.REPO}},
            "head": {"sha": HEAD, "repo": {"full_name": p.REPO}},
        }
        self.commit = {"parents": [{"sha": BASE}, {"sha": HEAD}], "tree": {"sha": TREE}}
        self.rules = [{"type": "pull_request"}]
        self.status = None

    def api(self, path, payload=None):
        self.calls.append((path, payload))
        if path == "user":
            return {"login": "Malnati"}
        if path.startswith("user/"):
            self.fail(path)
        if path == "pulls/50":
            return self.pr
        if path == "git/commits/" + MERGE:
            return self.commit
        if path == "rules/branches/main":
            return self.rules
        if path == "statuses/" + HEAD:
            self.status = dict(payload, id=10, creator={"login": "Malnati"})
            return self.status
        if path == "commits/" + HEAD + "/status":
            return {"sha": HEAD, "statuses": [self.status] if self.status else []}
        if path == "rulesets":
            self.assertEqual(payload["conditions"]["ref_name"]["include"], ["refs/heads/main"])
            self.rules.extend(payload["rules"])
            return {"id": 123}
        self.fail(path)

    def execute(self, run=lambda: None, enforce=True):
        with patch.object(p, "local_tree", return_value=TREE):
            p.publish(50, BASE, HEAD, "Malnati", self.api, run, enforce)

    def test_status_before_protection_and_idempotent_rule(self):
        self.execute()
        self.execute()
        writes = [path for path, data in self.calls if data]
        self.assertEqual(writes, ["statuses/" + HEAD, "rulesets", "statuses/" + HEAD])
        self.assertEqual(self.status["context"], "toolkit/ubuntu")
        self.assertEqual(self.status["state"], "success")
        self.assertTrue(self.rules[-1]["parameters"]["strict_required_status_checks_policy"])

    def test_failure_does_not_publish_success(self):
        def fail():
            raise subprocess.CalledProcessError(1, "checks")
        with self.assertRaises(subprocess.CalledProcessError):
            self.execute(fail)
        self.assertIsNone(self.status)
        self.assertEqual(len(self.rules), 1)

    def test_change_during_validation(self):
        for item, key, value in (
            (self.pr["head"], "sha", BASE),
            (self.pr["base"], "sha", HEAD),
            (self.commit["tree"], "sha", BASE),
            (self.commit, "parents", []),
            (self.pr, "mergeable", None),
            (self.pr["head"]["repo"], "full_name", "foreign/repo"),
        ):
            with self.subTest(key=key), patch.dict(item):
                with self.assertRaises(ValueError):
                    self.execute(lambda obj=item, k=key, v=value: obj.update({k: v}))
                self.assertIsNone(self.status)

    def test_wrong_identity_or_missing_pr_rule(self):
        with self.assertRaises(ValueError):
            p.publish(50, BASE, HEAD, "other", self.api, self.fail, False)
        self.rules.clear()
        with self.assertRaises(ValueError):
            self.execute(self.fail)
        self.assertIsNone(self.status)

    def test_denial_no_rule(self):
        api = self.api

        def denied(path, payload=None):
            if payload:
                raise PermissionError("statuses=write")
            return api(path, payload)

        with patch.object(self, "api", denied), self.assertRaises(PermissionError):
            self.execute()
        self.assertEqual(len(self.rules), 1)

    def test_no_protection_on_wrong_readback(self):
        api = self.api

        def stale(path, payload=None):
            if path.endswith("/status"):
                return {"sha": HEAD, "statuses": []}
            return api(path, payload)

        with patch.object(self, "api", stale), self.assertRaises(ValueError):
            self.execute()
        self.assertEqual(len(self.rules), 1)

    def test_credential_boundary(self):
        changes = {"AGENT_CODE_TOOLKIT_PAT": "fixture", "EXAMPLE_TEAM_PAT": "consumer",
                   "GITHUB_PAT": "legacy", "GH_TOKEN": "other", "MAKEFLAGS": "unsafe", "GITHUB_TOKEN": "other"}
        with patch.dict(os.environ, changes), patch.object(subprocess, "run") as command:
            command.return_value.stdout = json.dumps({"login": "Malnati"}) + "\n200\n"
            command.return_value.returncode = 0
            p.api("user")
            self.assertEqual(command.call_args.kwargs["input"], "Authorization: Bearer fixture\n")
            self.assertFalse(changes.keys() & command.call_args.kwargs["env"].keys())
            self.assertNotIn("fixture", str(command.call_args.args))
            command.reset_mock()
            p.validate(HEAD)
            self.assertTrue(command.call_count)
            for call in command.call_args_list:
                env = call.kwargs["env"]
                self.assertFalse(changes.keys() & env.keys())
                self.assertEqual(env["TOOLKIT_EXPECT_COMMIT"], HEAD)

    def test_unexpected_endpoint_or_write(self):
        with patch.object(subprocess, "run") as command:
            for path in ("user", "repos/other", "pulls/50", "statuses/HEAD"):
                with self.assertRaises(ValueError):
                    p.api(path, {"state": "success"})
            command.assert_not_called()

    def test_status_without_creating_rule(self):
        self.execute(enforce=False)
        self.assertEqual(self.status["state"], "success")
        self.assertEqual(self.rules, [{"type": "pull_request"}])

    def test_existing_loose_rule_requires_review(self):
        self.rules.append({"type": "required_status_checks", "parameters": {
            "strict_required_status_checks_policy": False,
            "required_status_checks": [{"context": p.CONTEXT}],
        }})
        with self.assertRaises(ValueError):
            self.execute(self.fail)
        self.assertIsNone(self.status)

    def test_no_fallback_to_consumer_or_generic_credentials(self):
        for key in ("EXAMPLE_TEAM_PAT", "GITHUB_PAT", "GH_TOKEN", "GITHUB_TOKEN"):
            with patch.dict(os.environ, {key: "wrong"}, clear=True), patch.object(subprocess, "run") as command:
                with self.assertRaises(ValueError):
                    p.api("user")
                command.assert_not_called()

    def test_container_uses_stdin_only(self):
        image = "sha256:" + "a" * 64
        secrets = {"AGENT_CODE_TOOLKIT_PAT": "fixture", "EXAMPLE_TEAM_PAT": "consumer"}
        with patch.dict(os.environ, secrets, clear=True), patch.object(subprocess, "run") as command:
            command.return_value.returncode = 0
            command.return_value.stdout = '{"login":"Malnati"}\n200\n'
            self.assertEqual(p.api("user", image=image)["login"], "Malnati")
            args = command.call_args.args[0]
            self.assertIn(image, args)
            self.assertIn("--read-only", args)
            self.assertIn("--pull=never", args)
            self.assertNotIn("--volume", args)
            self.assertNotIn("--mount", args)
            self.assertNotIn("fixture", str(args))
            self.assertNotIn("consumer", str(command.call_args))
            self.assertEqual(command.call_args.kwargs["input"], "Authorization: Bearer fixture\n")
            self.assertFalse(secrets.keys() & command.call_args.kwargs["env"].keys())

    def test_connector_does_not_count_as_pat(self):
        with patch.dict(os.environ, {"AGENT_CODE_TOOLKIT_PAT": "fixture"}), patch.object(subprocess, "run") as cmd:
            cmd.return_value.returncode = 0
            cmd.return_value.stdout = '{"login":"Malnati"}\n200\nredirected-app'
            with self.assertRaisesRegex(PermissionError, "OAuth"):
                p.api("user")

    def test_network_probe_never_uses_tokens(self):
        with patch.dict(os.environ, {"AGENT_CODE_TOOLKIT_PAT": "fixture"}), patch.object(subprocess, "run") as cmd:
            cmd.return_value.returncode = 0
            cmd.return_value.stdout = '{}\n401\n'
            self.assertTrue(p.probe(None))
            self.assertNotIn("fixture", str(cmd.call_args))
            cmd.return_value.stdout = '{}\n200\napp'
            self.assertFalse(p.probe(None))
            cmd.return_value.stdout = '{}\n200\n'
            self.assertFalse(p.probe(None))

    def test_no_unsafe_image_or_malformed_header(self):
        with patch.dict(os.environ, {"AGENT_CODE_TOOLKIT_PAT": "fixture"}), patch.object(subprocess, "run") as cmd:
            with self.assertRaises(ValueError):
                p.api("user", image="untrusted:latest")
            os.environ["AGENT_CODE_TOOLKIT_PAT"] = "bad\nX-Injection: value"
            with self.assertRaises(ValueError):
                p.api("user")
            cmd.assert_not_called()

    def test_probe_stops_before_credentials_or_build(self):
        args = ["publish_ubuntu.py", "--pr", "50", "--base", BASE, "--head", HEAD,
                "--login", "Malnati", "--publish", "--require-status"]
        with (patch("sys.argv", args), patch.object(p, "probe", return_value=False),
              patch.object(p, "api") as api, patch.object(p, "validate") as build,
              patch.dict(os.environ, {"AGENT_CODE_TOOLKIT_PAT": "fixture"})):
            self.assertEqual(p.main(), 1)
            api.assert_not_called()
            build.assert_not_called()

    def test_status_and_ruleset_access_denied(self):
        with patch.dict(os.environ, {"AGENT_CODE_TOOLKIT_PAT": "fixture"}), patch.object(subprocess, "run") as cmd:
            cmd.return_value.stdout = '{}\n403\n'
            for path, permission in (("statuses/" + HEAD, "statuses=write"), ("rulesets", "administration=write")):
                with self.assertRaisesRegex(PermissionError, permission):
                    p.api(path, {"context": p.CONTEXT})
                self.assertIn("https://api.github.com/repos/" + p.REPO + "/" + path, cmd.call_args.args[0])
