"""Tests for post-deploy-watch/scripts/watch.py and pr-review-setup/setup.py."""
import importlib.util
import json
import os
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "post-deploy-watch" / "scripts"))
import watch  # noqa: E402

WATCH = [sys.executable, "-I", str(ROOT / "post-deploy-watch" / "scripts" / "watch.py")]
SETUP = [sys.executable, "-I", str(ROOT / "pr-review-setup" / "setup.py")]
URL = {"name": "health", "url": "https://example.invalid/healthz", "max_latency_ms": 1000}
CONFIG = {**watch.DEFAULTS, "checks": [URL], "interval_sec": 0, "duration_min": 5}


def scripted(results):
    """A probe that returns the given results in order, then repeats the last one."""
    state = {"i": 0}

    def run(check):
        item = results[min(state["i"], len(results) - 1)]
        state["i"] += 1
        return item
    return run


def clock(step=20):
    state = {"now": 0}

    def tick():
        state["now"] += step
        return state["now"]
    return tick


OK, SLOW, DOWN, ERR = ({"status": 200, "latency_ms": 100}, {"status": 200, "latency_ms": 5000},
                       {"status": 503, "latency_ms": 100}, {"error": "URLError"})


class Watch(unittest.TestCase):
    def run_watch(self, results, baseline=None, **config):
        return watch.watch({**CONFIG, **config}, baseline or {"health": {**OK, "state": "ok"}},
                           run=scripted(results), sleep=lambda s: None, clock=clock())

    def test_healthy(self):
        self.assertEqual(self.run_watch([OK])["verdict"], "healthy")

    def test_two_bad_rounds_are_not_enough_by_default(self):
        self.assertEqual(self.run_watch([DOWN, DOWN, OK])["verdict"], "healthy")

    def test_confirmed_three_times_is_broken(self):
        outcome = self.run_watch([OK, DOWN, DOWN, DOWN])
        self.assertEqual(outcome["verdict"], "broken")
        self.assertIn("503", outcome["alerts"][0]["reason"])
        self.assertEqual(self.run_watch([SLOW, SLOW, SLOW])["verdict"], "broken")
        self.assertEqual(self.run_watch([DOWN, DOWN], confirm=2)["verdict"], "broken")

    def test_unreadable_signal_is_uncertain(self):
        self.assertEqual(self.run_watch([ERR])["verdict"], "uncertain")

    def test_a_service_that_stops_answering_is_never_healthy(self):
        gone = {"down": "URLError"}                      # connection refused or timed out
        self.assertEqual(watch.judge(URL, gone)[0], "bad")
        self.assertEqual(self.run_watch([OK, gone, gone, gone])["verdict"], "broken")
        self.assertEqual(self.run_watch([OK, ERR])["verdict"], "uncertain")          # fine once, then unreadable
        self.assertEqual(self.run_watch([DOWN, ERR, DOWN, ERR, DOWN])["verdict"], "broken")  # unreadable rounds do not reset
        self.assertEqual(self.run_watch([OK] * 14 + [DOWN, DOWN])["verdict"], "uncertain")   # ended while still bad
        self.assertEqual(self.run_watch([DOWN, DOWN, OK])["verdict"], "healthy")

    def test_numbers_and_rounds(self):
        check = {"name": "errors", "command": "x", "max": 5}
        self.assertEqual(watch.judge(check, {"value": float("nan")})[0], "unknown")
        self.assertIn("error", watch.probe({"name": "n", "command": "echo nan", "max": 5}))
        self.assertIn("error", watch.probe({"name": "n", "command": "exit 3", "max": 5}))
        self.assertIn("down", watch.probe({"name": "h", "url": "http://127.0.0.1:9/", "timeout_sec": 1}))
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "watch.json"
            path.write_text(json.dumps({"checks": [URL], "interval_sec": 60, "duration_min": 1, "confirm": 3}))
            with self.assertRaises(ValueError):       # two rounds can never confirm three times
                watch.load_config(path)

    def test_bad_before_the_deploy_is_skipped(self):
        outcome = self.run_watch([DOWN, DOWN, DOWN], baseline={"health": {**DOWN, "state": "bad"}})
        self.assertEqual((outcome["verdict"], outcome["skipped"]), ("uncertain", ["health"]))

    def test_only_written_limits_count(self):
        check = {"name": "errors", "command": "x", "max": 5}
        self.assertEqual(watch.judge(check, {"value": 6})[0], "bad")
        self.assertEqual(watch.judge(check, {"value": 5})[0], "ok")
        no_limit = {"name": "health", "url": "u"}
        self.assertEqual(watch.judge(no_limit, {"status": 200, "latency_ms": 9000})[0], "ok")
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "watch.json"
            path.write_text(json.dumps({"checks": [{"name": "errors", "command": "x"}]}))
            with self.assertRaises(ValueError):
                watch.load_config(path)

    def test_decision(self):
        self.assertEqual(watch.decide("healthy", "auto", True), "healthy")
        self.assertEqual(watch.decide("uncertain", "auto", True), "uncertain")
        self.assertEqual(watch.decide("broken", "auto", True), "rolled_back")
        self.assertEqual(watch.decide("broken", "approve", True), "needs_approval")
        self.assertEqual(watch.decide("broken", "auto", False), "needs_approval")

    def test_cli_rolls_back_when_confirmed(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "errors").write_text("0\n")
            config = {"checks": [{"name": "errors", "command": f"cat {folder / 'errors'}", "max": 5}],
                      "interval_sec": 0, "duration_min": 0.02, "confirm": 2,
                      "rollback_command": f"touch {folder / 'rolled-back'}", "rollback_mode": "approve"}
            (folder / "watch.json").write_text(json.dumps(config))
            base = [*WATCH, "baseline", "--config", str(folder / "watch.json"), "--out", str(folder / "base.json")]
            self.assertEqual(subprocess.run(base, capture_output=True).returncode, 0)
            run = [*WATCH, "watch", "--config", str(folder / "watch.json"), "--baseline", str(folder / "base.json"),
                   "--sha", "abc", "--prs", "12", "--paths", "src/cart.py", "--incidents", str(folder / "incidents.jsonl")]
            self.assertEqual(subprocess.run(run, capture_output=True).returncode, 0)
            (folder / "errors").write_text("40\n")
            held = subprocess.run([*run, "--execute"], capture_output=True)
            self.assertEqual(held.returncode, 11)
            self.assertFalse((folder / "rolled-back").exists())
            config["rollback_mode"] = "auto"
            (folder / "watch.json").write_text(json.dumps(config))
            dry = subprocess.run(run, capture_output=True)
            self.assertEqual(dry.returncode, 11)
            self.assertFalse((folder / "rolled-back").exists())
            done = subprocess.run([*run, "--execute"], capture_output=True)
            self.assertEqual(done.returncode, 10)
            self.assertTrue((folder / "rolled-back").exists())
            records = [json.loads(line) for line in (folder / "incidents.jsonl").read_text().splitlines()]
            self.assertEqual([r["action"] for r in records][-1], "rollback")
            self.assertEqual(records[0]["paths"], ["src/cart.py"])
            self.assertNotIn("rollback_command", json.loads(done.stdout))   # the command may hold secrets

    def test_cli_keeps_the_record_when_the_rollback_fails(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "errors").write_text("40\n")
            config = {"checks": [{"name": "errors", "command": f"cat {folder / 'errors'}", "max": 5}],
                      "interval_sec": 0, "duration_min": 0.02, "confirm": 2,
                      "rollback_command": "echo no such release >&2; exit 7"}
            (folder / "watch.json").write_text(json.dumps(config))
            record = folder / "new" / "folder" / "incidents.jsonl"     # the folder does not exist yet
            run = [*WATCH, "watch", "--config", str(folder / "watch.json"), "--sha", "abc", "--prs", "#12, 13",
                   "--paths", "src/a.py, src/b.py", "--execute", "--incidents", str(record)]
            done = subprocess.run(run, capture_output=True, text=True)
            self.assertEqual(done.returncode, 11)
            report = json.loads(done.stdout)
            self.assertEqual((report["rollback_exit"], report["rollback_error"]), (7, "no such release"))
            saved = json.loads(record.read_text())
            self.assertEqual((saved["prs"], saved["paths"], saved["action"]),
                             ([12, 13], ["src/a.py", "src/b.py"], "rollback failed (exit 7)"))
            bad = subprocess.run([*run[:run.index("--prs") + 1], "twelve", *run[run.index("--prs") + 2:]],
                                 capture_output=True, text=True)
            self.assertEqual(bad.returncode, 1)          # refused before watching, not after rolling back
            self.assertEqual(len(record.read_text().splitlines()), 1)
            no_paths = subprocess.run([*WATCH, "watch", "--config", str(folder / "watch.json"), "--sha", "abc",
                                       "--incidents", str(record)], capture_output=True, text=True)
            self.assertIn("--paths", no_paths.stderr)


class Setup(unittest.TestCase):
    def test_install(self):
        with tempfile.TemporaryDirectory() as temp:
            subprocess.run(["git", "init", "-q", "-b", "main", temp], check=True)
            target = Path(temp)
            dry = subprocess.run([*SETUP, temp, "--dry-run"], capture_output=True, text=True)
            self.assertEqual(dry.returncode, 0)
            self.assertFalse((target / ".github").exists())
            refused = subprocess.run([*SETUP, temp, "--apply"], capture_output=True, text=True)
            self.assertNotEqual(refused.returncode, 0)
            (target / ".github").mkdir()
            (target / ".github" / "pull_request_template.md").write_text("ours\n")
            done = subprocess.run([*SETUP, temp, "--apply", "--auto-merge", "medium", "--sensitive", "src/core/**"],
                                  capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn("KEEP  .github/pull_request_template.md", done.stdout)
            self.assertIn("Warning: no workflow", done.stdout)       # no CI yet: nothing would ever auto-merge
            self.assertIn("Note: no REVIEW.md", done.stdout)
            (target / "REVIEW.md").write_text("## Rules\n")
            (target / ".github" / "workflows" / "ci.yml").write_text("on: [pull_request]\n")
            config = json.loads((target / ".github" / "pr-review" / "config.json").read_text())
            self.assertEqual((config["auto_merge"], config["sensitive_paths"]), ("medium", ["src/core/**"]))
            workflow = (target / ".github" / "workflows" / "pr-review.yml").read_text()
            self.assertIn("--post --merge-if-ready --wait-ci 20", workflow)
            self.assertIn("contents: write", workflow)
            self.assertEqual((target / ".github" / "pr-review" / "review.py").read_bytes(),
                             (ROOT / "kit" / "review.py").read_bytes())
            again = subprocess.run([*SETUP, temp, "--apply", "--auto-merge", "medium", "--sensitive", "src/core/**"],
                                   capture_output=True, text=True)
            self.assertEqual(again.returncode, 0)
            self.assertNotIn("WRITE", again.stdout)
            self.assertNotIn("Warning", again.stdout)
            self.assertNotIn("Note: no REVIEW.md", again.stdout)
            changed = subprocess.run([*SETUP, temp, "--apply", "--auto-merge", "low"], capture_output=True, text=True)
            self.assertNotEqual(changed.returncode, 0)

    def test_dry_run_shows_what_the_sensitive_paths_match(self):
        with tempfile.TemporaryDirectory() as temp:
            subprocess.run(["git", "init", "-q", "-b", "main", temp], check=True)
            target = Path(temp)
            for name in ("src/auth/login.py", "src/auth/tests/test_login.py", "src/identity/session.py",
                         "Dockerfile", "docs/security.md", "src/cart.py"):
                (target / name).parent.mkdir(parents=True, exist_ok=True)
                (target / name).write_text("x\n")
            plain = subprocess.run([*SETUP, temp, "--dry-run"], capture_output=True, text=True)
            self.assertIn("built in: Dockerfile, src/auth/ (1)", plain.stdout)   # tests and docs do not count
            picked = subprocess.run([*SETUP, temp, "--dry-run", "--sensitive", "src/identity/**",
                                     "--sensitive", "src/pay/**"], capture_output=True, text=True)
            self.assertIn("--sensitive 'src/identity/**': 1 file(s), e.g. src/identity/session.py", picked.stdout)
            self.assertIn("--sensitive 'src/pay/**': 0 file(s) (matches nothing", picked.stdout)
            self.assertFalse((target / ".github").exists())

    def test_hook_recognises_only_a_real_pr_create(self):
        spec = importlib.util.spec_from_file_location("hook_pre_pr", ROOT / "pr-review-setup/kit/hook_pre_pr.py")
        hook = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hook)
        for command in ("gh pr create --fill", "cd sub && gh pr create", "gh -R me/app pr create --fill",
                        "gh --repo me/app pr create", "GH_TOKEN=x gh pr create", "echo hi\ngh pr create",
                        "(cd x; gh pr create)", 'bash -c "gh pr create --fill"',
                        "gh pr create --body \"$(cat <<'EOF'\nIt's a fix\nEOF\n)\""):
            self.assertTrue(hook.creates_pr(command), command)
        for command in ('git commit -m "docs: explain gh pr create"', 'echo "run gh pr create later"',
                        'grep -rn "gh pr create" docs/', "gh pr create-something", "gh pr view 3",
                        'echo "x; gh pr create --fill"', "# gh pr create", "ls"):
            self.assertFalse(hook.creates_pr(command), command)

    def test_installed_hook_command_works_from_a_subfolder_and_never_blocks_other_commands(self):
        with tempfile.TemporaryDirectory() as temp:
            target = Path(temp).resolve()
            subprocess.run(["git", "init", "-q", "-b", "main", str(target)], check=True)
            subprocess.run(["git", "-C", str(target), "-c", "user.email=a@b", "-c", "user.name=a", "commit", "-q",
                            "--allow-empty", "-m", "init"], check=True)
            out = subprocess.run([*SETUP, str(target), "--apply", "--auto-merge", "off"], capture_output=True, text=True)
            command = json.loads(out.stdout[out.stdout.index('{\n  "hooks"'):])["hooks"]["PreToolUse"][0]["hooks"][0]["command"]
            sub = target / "src" / "deep"
            sub.mkdir(parents=True)

            def run(tool_command, project=target):
                event = json.dumps({"tool_name": "Bash", "tool_input": {"command": tool_command}, "cwd": str(sub)})
                return subprocess.run(["sh", "-c", command], input=event, capture_output=True, text=True, cwd=sub,
                                      env={**os.environ, "CLAUDE_PROJECT_DIR": str(project)}).returncode

            self.assertEqual(run("ls"), 0)                       # an unrelated command passes from a subfolder
            self.assertEqual(run("gh pr create --fill"), 2)      # no local review yet
            self.assertEqual(run("gh pr create", project=target / "nowhere"), 0)   # a missing script never blocks

    def test_update_raises_the_level_and_keeps_edited_settings(self):
        with tempfile.TemporaryDirectory() as temp:
            subprocess.run(["git", "init", "-q", "-b", "main", temp], check=True)
            target = Path(temp)
            subprocess.run([*SETUP, temp, "--apply", "--auto-merge", "off"], check=True, capture_output=True)
            settings = target / ".github" / "pr-review" / "config.json"
            edited = json.loads(settings.read_text())
            edited.update(sensitive_paths=["src/core/**"], skip_labels=["skip-review"])
            settings.write_text(json.dumps(edited))
            (target / ".github" / "pr-review" / "review.py").write_text("# an older kit\n")
            flow = target / ".github" / "workflows" / "pr-review.yml"
            bumped = "actions/checkout@0123456789abcdef0123456789abcdef01234567 # v9.9.9"   # e.g. a Dependabot bump
            flow.write_text(re.sub(r"actions/checkout@\S+ # \S+", bumped, flow.read_text()))
            preview = subprocess.run([*SETUP, temp, "--dry-run", "--update", "--auto-merge", "medium"],
                                     capture_output=True, text=True)
            self.assertIn("UPDATE .github/workflows/pr-review.yml", preview.stdout)
            self.assertNotIn("--merge-if-ready", (target / ".github" / "workflows" / "pr-review.yml").read_text())
            subprocess.run([*SETUP, temp, "--apply", "--update", "--auto-merge", "medium", "--anthropic-model", "claude-x"],
                           check=True, capture_output=True)
            config = json.loads(settings.read_text())
            self.assertEqual((config["auto_merge"], config["sensitive_paths"], config["skip_labels"], config["anthropic_model"]),
                             ("medium", ["src/core/**"], ["skip-review"], "claude-x"))
            workflow = (target / ".github" / "workflows" / "pr-review.yml").read_text()
            self.assertIn("--merge-if-ready", workflow)
            self.assertIn("contents: write", workflow)
            self.assertIn(bumped, workflow)                     # the repository's own action pin survives
            self.assertEqual((target / ".github" / "pr-review" / "review.py").read_bytes(),
                             (ROOT / "kit" / "review.py").read_bytes())

    def test_config_reference_lists_every_setting_with_its_default(self):
        sys.path.insert(0, str(ROOT / "kit"))
        import review as kit
        text = (ROOT / "pr-review-setup" / "references" / "config.md").read_text(encoding="utf-8")
        listed = re.findall(r"(?m)^\| `(\w+)` \| `(.+?)` \|", text)
        self.assertEqual({key: json.loads(value) for key, value in listed}, kit.DEFAULTS)

    def test_off_keeps_the_workflow_read_only(self):
        with tempfile.TemporaryDirectory() as temp:
            subprocess.run(["git", "init", "-q", "-b", "main", temp], check=True)
            subprocess.run([*SETUP, temp, "--apply", "--auto-merge", "off"], check=True, capture_output=True)
            workflow = (Path(temp) / ".github" / "workflows" / "pr-review.yml").read_text()
            self.assertIn("contents: read", workflow)
            self.assertNotIn("--merge-if-ready", workflow)


if __name__ == "__main__":
    unittest.main()
