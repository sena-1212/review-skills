"""Tests for kit/review.py and kit/learn.py. Run: python3 scripts/check_repo.py --tests"""
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "kit"))
import learn  # noqa: E402
import review as kit  # noqa: E402

EXAMPLE = json.loads((ROOT / "pr-review" / "examples" / "review.json").read_text(encoding="utf-8"))
CHARGE_PATCH = ("@@ -3,5 +3,5 @@\n-MINIMUM_CENTS = 500\n+MINIMUM_CENTS = 100\n \n def charge_status(cents):\n"
                "-    if cents < MINIMUM_CENTS:\n+    if cents <= MINIMUM_CENTS:\n         return \"rejected\"")


def changed(path, patch="@@ -1 +1 @@\n-a\n+b", plus=1, minus=1):
    return {"filename": path, "additions": plus, "deletions": minus, "patch": patch}


def clean_review(**extra):
    green = {"grade": "green", "reason_ko": "좋아요", "reason_en": "Fine"}
    return {"intent": "의도", "architecture": "구조", "comments": [],
            "assessments": {"intent": green, "architecture": green, "tests": green, "impact": green},
            "irreversible": {"flag": False, "reason": ""}, **extra}


class Score(unittest.TestCase):
    def test_grades(self):
        self.assertEqual(kit.score([changed("docs/guide.md")])["grade"], "low")
        self.assertEqual(kit.score([changed("src/cart.py")])["score"], 32)
        self.assertEqual(kit.score([changed("src/payments/charge.py")])["grade"], "high")

    def test_review_files_are_high(self):
        for path in ("REVIEW.md", ".github/pr-review/config.json", ".github/workflows/pr-review.yml",
                     "CLAUDE.md", "AGENTS.md", "packages/api/CLAUDE.md", "src/REVIEW.md",
                     # agent settings, hooks and skills, and Git hooks: a Markdown skill file is not "docs"
                     ".claude/settings.json", ".claude/hooks/pre.sh", ".claude/skills/pr-review/SKILL.md",
                     "apps/web/.claude/skills/x/SKILL.md", ".mcp.json", ".codex/config.toml",
                     ".husky/pre-commit", ".githooks/pre-push",
                     ".agents/skills/pr-review/SKILL.md", ".agents/skills/pr-review/kit/review.py"):
            self.assertEqual(kit.score([changed(path)])["grade"], "high", path)
        self.assertEqual(kit.score([changed("docs/claude/guide.md")])["grade"], "low")

    def test_repository_paths(self):
        config = kit.load_config(json.dumps({"sensitive_paths": ["src/core/**", "app/main.*"]}))
        self.assertEqual(kit.score([changed("src/core/db/pool.py")], config)["grade"], "high")
        self.assertEqual(kit.score([changed("app/main.py")], config)["grade"], "high")
        self.assertEqual(kit.score([changed("src/corelib/x.py")], config)["grade"], "medium")

    def test_incident_paths_expire(self):
        from datetime import date
        text = (f"# PR 이력\n\n{kit.RISKY_HEADING}\n\n- `src/search/index.py` · 장애 2026-12-01\n"
                "- `src/batch/` · revert abc1234 2026-11-20\n- `src/old.py` · 장애 2026-06-01\n"
                "- `src/cart.py` · 🟠 32 · #7\n\n## 있었던 일 / History\n")
        today = date(2026, 12, 5)
        paths = kit.incident_paths(text, 90, today)
        self.assertEqual(paths, ["src/search/index.py", "src/batch/"])
        self.assertIn("src/old.py", kit.incident_paths(text, 365, today))
        self.assertEqual(kit.score([changed("src/search/index.py")], None, paths)["grade"], "high")
        self.assertEqual(kit.score([changed("src/batch/sync.py")], None, paths)["grade"], "high")
        self.assertEqual(kit.score([changed("src/old.py")], None, paths)["grade"], "medium")
        self.assertEqual(kit.score([changed("src/cart.py")], None, paths)["grade"], "medium")

    def test_tests_and_docs_are_named_by_folder_or_file_pattern(self):
        for path in ("db/migrations/0003_add_test_table.sql", "src/payments/checkout_test_mode.py",
                     ".github/workflows/test.yml", ".github/workflows/docs/deploy.yml"):
            self.assertEqual(kit.score([changed(path)])["grade"], "high", path)
        for path in ("tests/auth/test_login.py", "docs/deploy.md", "src/auth/login.test.ts", "src/auth/login_test.go"):
            self.assertEqual(kit.score([changed(path)])["grade"], "low", path)
        self.assertEqual(kit.score([changed("api/spec/routes.py")], incidents={"api/spec/routes.py"})["grade"], "high")

    def test_security_infrastructure_and_deployment_files_are_high(self):
        for path in ("src/authentication/login.py", "api/oauth/token.py", "src/oauth_client.py",
                     "src/security/headers.py", "lib/crypto/sign.ts", "infra/network/vpc.yaml", "ops/main.tf",
                     "Dockerfile", "services/api/Dockerfile.prod", "docker-compose.yml", "Jenkinsfile",
                     ".gitlab-ci.yml", ".circleci/config.yml", ".github/actions/build/action.yml",
                     "scripts/release.sh", "k8s/deployments/api.yaml"):
            self.assertEqual(kit.score([changed(path)])["grade"], "high", path)
        for path in ("src/releasenotes.py", "src/infrared/sensor.py", "tests/Dockerfile", "src/author/profile.py",
                     "src/authenticationless.py"):
            self.assertNotEqual(kit.score([changed(path)])["grade"], "high", path)

    def test_dependency_files_are_high_only_when_the_repository_lists_them(self):
        for path in ("package.json", "web/package-lock.json", "requirements-dev.txt", "go.mod", "Cargo.lock"):
            self.assertEqual(kit.score([changed(path)])["grade"], "medium", path)
        config = kit.load_config(json.dumps({"sensitive_paths": ["**/package.json", "**/package-lock.json"]}))
        self.assertEqual(kit.score([changed("package.json")], config)["grade"], "high")
        self.assertEqual(kit.score([changed("web/package-lock.json")], config)["grade"], "high")

    def test_a_skipped_file_without_a_patch_adds_no_points(self):
        image = {"filename": "docs/logo.png", "additions": 0, "deletions": 0, "binary": True}
        self.assertEqual(kit.score([changed("docs/guide.md"), image])["grade"], "low")
        source = {"filename": "src/big.py", "additions": 9000, "deletions": 0}
        self.assertIn(24, [points for points, _ in kit.score([changed("docs/guide.md"), source])["reasons"]])

    def test_size(self):
        big = kit.score([changed("src/a.py", plus=150, minus=60, patch="")])
        self.assertIn(12, [points for points, _ in big["reasons"]])
        self.assertTrue(big["split"])
        self.assertEqual(kit.score([changed("db/migrations/0002_add.sql")])["grade"], "high")

    def test_config_is_validated(self):
        with self.assertRaises(ValueError):
            kit.load_config('{"auto_merge": "high"}')
        with self.assertRaises(ValueError):
            kit.load_config('{"surprise": 1}')
        with self.assertRaises(ValueError):
            kit.load_config('{"max_model_kb": 0}')
        with self.assertRaises(ValueError):
            kit.load_config('{"model_timeout_sec": "180"}')


class Review(unittest.TestCase):
    files = [changed("store/payments/charge.py", CHARGE_PATCH, 2, 2)]

    def test_example_is_valid_and_red(self):
        review = kit.validate_review(EXAMPLE, self.files)
        self.assertEqual(review["comments"][0]["severity"], "blocking")
        self.assertEqual(kit.rule_ids(review), ["R-01"])
        self.assertEqual(kit.overall_signal(kit.score(self.files), review), "red")

    def test_a_long_text_is_shortened_and_the_review_is_kept(self):
        raw = clean_review()
        raw["assessments"]["tests"] = {**raw["assessments"]["tests"], "reason_ko": "가" * 91}
        reason = kit.validate_review(raw, self.files)["assessments"]["tests"]["reason_ko"]
        self.assertEqual((len(reason), reason[-1]), (90, "…"))          # a table cell: shortened, review kept
        line = kit.validate_review(EXAMPLE, self.files)["comments"][0]["line"]
        raw["intent"] = "가" * 1201
        raw["comments"] = [{"path": self.files[0]["filename"], "line": line, "severity": "blocking", "body": "나" * 1201},
                           {"path": "src/other.py", "line": 1, "severity": "blocking", "body": "다" * 1201}]
        review = kit.validate_review(raw, self.files)                  # one long finding used to drop them all
        for text in (review["intent"], review["comments"][0]["body"], review["unanchored_blockers"][0]):
            self.assertEqual((len(text), text[-1]), (1200, "…"))
        self.assertIn("within 1200 characters", kit.instructions("Korean"))

    def test_blocking_findings_are_never_left_out_and_the_rest_are_counted(self):
        patch = "@@ -0,0 +1,14 @@\n" + "\n".join(f"+line{n}" for n in range(1, 15))
        found = [{"path": "src/cart.py", "line": n, "body": f"문제 {n}", "severity": "minor" if n <= 7 else "blocking"}
                 for n in range(1, 15)]
        found += [{"path": "src/other.py", "line": n, "body": f"줄 없는 문제 {n}", "severity": "blocking"} for n in range(6)]
        review = kit.validate_review(clean_review(comments=found), [changed("src/cart.py", patch, 14, 0)])
        self.assertEqual([c["severity"] for c in review["comments"]], ["blocking"] * 7 + ["minor"] * 5)
        self.assertEqual((review["more_findings"], len(review["unanchored_blockers"])), (2, 6))
        self.assertIn("2건 생략", kit.review_md(kit.score(self.files), review, "로컬 리뷰"))    # shown locally too
        self.assertNotIn("more_findings", kit.validate_review(clean_review(), self.files))

    def test_customer_impact_is_assessed_and_red_goes_to_a_person(self):
        raw = clean_review()
        del raw["assessments"]["impact"]
        with self.assertRaisesRegex(ValueError, r"assessments\.impact is missing"):
            kit.validate_review(raw, self.files)
        saved = kit.validate_review(raw, self.files, allow_legacy=True)    # an eval review saved before impact
        self.assertNotIn("impact", saved["assessments"])
        raw["assessments"]["impact"] = {"grade": "red", "reason_ko": "결제 금액이 바뀌어요", "reason_en": "Changes charges"}
        review = kit.validate_review(raw, self.files)
        self.assertEqual(kit.overall_signal(kit.score([changed("docs/guide.md")]), review), "red")

    def test_a_blocking_finding_the_code_contradicts_becomes_a_suggestion(self):
        review = {"comments": [{"path": "src/cart.py", "line": 1, "severity": "blocking", "body": "cut_text가 없어요"},
                               {"path": "src/cart.py", "line": 2, "severity": "minor", "body": "이름"}]}
        sent = {}

        def ask(system, context):
            sent.update(json.loads(context))
            return {"verdicts": [{"index": 0, "real": False, "reason": "377줄에 정의돼 있다"}]}
        result = kit.verify_blocking(review, self.files, ask, "Korean", lambda path: "def cut_text(): ...", 100_000)
        self.assertEqual(sent["findings"][0]["file_text"], "def cut_text(): ...")    # only blocking ones, whole file
        self.assertEqual(len(sent["findings"]), 1)
        self.assertEqual((result["downgraded"], review["comments"][0]["severity"]), (1, "suggestion"))
        self.assertIn("377줄에 정의돼 있다", review["comments"][0]["body"])
        kept = {"comments": [{"path": "src/cart.py", "line": 1, "severity": "blocking", "body": "진짜 버그"}]}
        failed = kit.verify_blocking(kept, self.files, lambda *a: {}, "Korean", lambda path: None, 100_000)
        self.assertEqual((failed["failed"], kept["comments"][0]["severity"]), (True, "blocking"))  # unsure: keep

    def test_the_reason_a_finding_was_downgraded_is_never_cut(self):
        reason = "377줄에 이미 정의돼 있다"
        for size in (300, 1190, 1200):
            review = {"comments": [{"path": "src/cart.py", "line": 1, "severity": "blocking", "body": "가" * size}]}
            kit.verify_blocking(review, self.files, lambda *a: {"verdicts": [{"index": 0, "real": False, "reason": reason}]},
                                "Korean", lambda path: "x", 100_000)
            body = review["comments"][0]["body"]
            self.assertTrue(body.endswith(f"(검증 / Check: {reason})"))
            self.assertLessEqual(len(body), kit.MAX_TEXT)

    def test_a_blocking_finding_may_point_at_an_unchanged_line_of_the_diff(self):
        patch = "@@ -1,3 +1,2 @@\n def pay(user):\n-    check(user)\n     charge(user)"      # the bug is a deleted line
        found = [{"path": "src/cart.py", "line": 2, "severity": severity, "body": severity}
                 for severity in ("blocking", "suggestion")]
        review = kit.validate_review(clean_review(comments=found), [changed("src/cart.py", patch, 0, 1)])
        self.assertEqual([(c["line"], c["severity"]) for c in review["comments"]], [(2, "blocking")])
        self.assertNotIn("unanchored_blockers", review)

    def test_the_model_is_told_where_to_put_a_problem_caused_by_deleted_code(self):
        self.assertIn("caused by deleted code, use the nearest unchanged line", kit.instructions("Korean"))

    def test_irreversible_is_required_and_red(self):
        raw = clean_review()
        del raw["irreversible"]
        with self.assertRaises(ValueError):
            kit.validate_review(raw, self.files)
        flagged = kit.validate_review(clean_review(irreversible={"flag": True, "reason": "주문 테이블을 지워요"}),
                                      [changed("src/cart.py")])
        self.assertEqual(kit.overall_signal(kit.score([changed("src/cart.py")]), flagged), "red")

    def test_comment_off_the_diff_is_dropped_but_blocker_kept(self):
        raw = clean_review(comments=[
            {"path": "src/cart.py", "line": 99, "severity": "suggestion", "body": "다른 줄"},
            {"path": "src/cart.py", "line": 99, "severity": "blocking", "body": "줄 없는 막음"}])
        review = kit.validate_review(raw, [changed("src/cart.py")])
        self.assertEqual(review["comments"], [])
        self.assertEqual(review["unanchored_blockers"], ["줄 없는 막음"])

    def test_walkthrough_never_breaks_or_changes_a_review(self):
        plain = kit.validate_review(clean_review(), self.files)
        self.assertNotIn("walkthrough", plain)
        self.assertNotIn("Walkthrough", kit.review_md(kit.score(self.files), plain, "source"))
        shown = kit.review_md(kit.score(self.files), kit.validate_review(EXAMPLE, self.files), "source")
        self.assertIn("```mermaid\nsequenceDiagram", shown)  # a valid walkthrough is rendered without an error
        layer = {"layer": "L", "summary": "S", "files": ["store/payments/charge.py", "not/in/pr.py", "store/*/x`y"]}
        raw = clean_review(walkthrough={"summary": "요약", "diagram": "sequenceDiagram\nA->>B: hi\nclick A href x",
                                        "changes": [{"cohort": "C", "layers": [layer]},
                                                    {"cohort": "D", "layers": [{**layer, "files": ["other.py"]}]}]})
        walk = kit.validate_review(raw, self.files)["walkthrough"]
        self.assertEqual([c["cohort"] for c in walk["changes"]], ["C"])  # a cohort with no PR file is dropped
        self.assertEqual(walk["changes"][0]["layers"][0]["files"], ["store/payments/charge.py"])
        self.assertNotIn("diagram", walk)  # one line outside the sequence grammar drops the diagram
        broken = kit.validate_review(clean_review(walkthrough={"summary": ""}), self.files)
        self.assertNotIn("walkthrough", broken)
        self.assertEqual(kit.overall_signal(kit.score(self.files), broken),
                         kit.overall_signal(kit.score(self.files), plain))

    def test_posted_text(self):
        comment = {"path": "a.py", "line": 1, "severity": "blocking",
                   "body": "[R-02] total_cents <= 0 은 https://evil.example 참고, www.x.io @team"}
        posted = kit.inline_body(comment)
        self.assertIn("<!-- pr-review-rule: R-02 -->", posted)
        self.assertNotIn("https://", posted)   # a zero-width space keeps the URL from becoming a link
        self.assertNotIn("www.x", posted)
        self.assertEqual(kit.plain_md(posted), comment["body"])  # what goes back to the model on a re-review

    def test_a_long_irreversible_reason_is_cut_not_rejected(self):
        review = kit.validate_review(clean_review(irreversible={"flag": True, "reason": "가" * 400}), self.files)
        self.assertEqual(len(review["irreversible"]["reason"]), 200)

    def test_walkthrough_files_are_paths_or_whole_folders(self):
        files = [changed("a" * 34 + ".py"), changed("src/x.py")]
        layer = {"layer": "L", "summary": "S", "files": ["*a" * 17 + "b", "src/*", "s*c/x.py", "src/x.py"]}
        raw = clean_review(walkthrough={"summary": "s", "diagram": "", "changes": [{"cohort": "C", "layers": [layer]}]})
        walk = kit.validate_review(raw, files)["walkthrough"]  # returns at once: no pattern matching
        self.assertEqual(walk["changes"][0]["layers"][0]["files"], ["src/*", "src/x.py"])

    def test_diagram_grammar(self):
        good = "```mermaid\nsequenceDiagram\nparticipant A\nA->>B: 호출 (1)\nB-->>A: 응답\n```"
        self.assertEqual(kit.clean_diagram(good), "sequenceDiagram\n  participant A\n  A->>B: 호출 (1)\n  B-->>A: 응답")
        for bad in ("graph TD\nA-->B\nB-->C", "sequenceDiagram\nparticipant A\nparticipant B",
                    "sequenceDiagram\nA->>B: x\n%%{init: {}}%%", "sequenceDiagram\nA->>B: <b>x</b>\nB-->>A: y", None):
            self.assertEqual(kit.clean_diagram(bad), "")


class Gate(unittest.TestCase):
    medium = kit.score([changed("src/cart.py")])
    review = kit.validate_review(clean_review(), [changed("src/cart.py")])

    def decide(self, level="medium", ci="passed", risk=None, review=None, **options):
        config = kit.load_config(json.dumps({"auto_merge": level}))
        return kit.gate(risk or self.medium, review or self.review, ci, config, **options)[0]

    def test_levels(self):
        self.assertTrue(self.decide("medium"))
        self.assertFalse(self.decide("low"))
        self.assertFalse(self.decide("off"))
        self.assertTrue(self.decide("low", risk=kit.score([changed("docs/a.md")])))

    def test_reasons(self):
        config = kit.load_config(json.dumps({"auto_merge": "medium"}))
        risk = kit.score([changed("src/cart.py")])
        self.assertIn("라운드", kit.gate(risk, None, "passed", config, capped=True)[1])
        self.assertTrue(kit.gate(risk, None, "passed", config, posted="orange")[0])   # a rerun on the same commit
        self.assertFalse(kit.gate(risk, None, "passed", config, posted="red")[0])
        self.assertFalse(kit.gate(risk, None, "passed", config)[0])

    def test_every_doubt_goes_to_a_person(self):
        self.assertFalse(self.decide(ci="pending"))
        self.assertFalse(self.decide(ci="unknown"))
        self.assertFalse(self.decide(switch="off"))
        self.assertFalse(self.decide(capped=True))
        self.assertFalse(self.decide(awaiting_review=True))
        self.assertFalse(self.decide(risk=kit.score([changed("src/auth/login.py")])))
        flagged = kit.validate_review(clean_review(irreversible={"flag": True, "reason": "메일 발송"}),
                                      [changed("src/cart.py")])
        self.assertFalse(self.decide(review=flagged))


class Providers(unittest.TestCase):
    both = {"PR_REVIEW_OPENAI_API_KEY": "o", "PR_REVIEW_ANTHROPIC_API_KEY": "a"}

    def test_auto_prefers_the_other_vendor(self):
        config = kit.load_config(json.dumps({"anthropic_model": "claude-x"}))
        self.assertEqual(kit.pick_provider(config, self.both, {"body": "Generated with Claude Code"}), "openai")
        self.assertEqual(kit.pick_provider(config, self.both, {"head": {"ref": "codex/fix-cart"}}), "anthropic")
        self.assertIsNone(kit.pick_provider(config, {}, {}))

    def test_a_model_name_never_goes_to_the_wrong_vendor(self):
        codex_pr = {"head": {"ref": "codex/fix-cart"}}
        plain = kit.load_config(None)
        # Both keys, one generic name: it is unclear whose it is, so Anthropic is not used at all.
        generic = {**self.both, "PR_REVIEW_MODEL": "some-model"}
        self.assertEqual(kit.pick_provider(plain, generic, codex_pr), "openai")
        self.assertEqual(kit.model_name("openai", plain, generic), kit.OPENAI_DEFAULT_MODEL)
        self.assertEqual(kit.model_name("anthropic", plain, generic), "")
        named = {**self.both, "PR_REVIEW_ANTHROPIC_MODEL": "claude-x", "PR_REVIEW_OPENAI_MODEL": "gpt-x"}
        self.assertEqual(kit.pick_provider(plain, named, codex_pr), "anthropic")
        self.assertEqual((kit.model_name("anthropic", plain, named), kit.model_name("openai", plain, named)),
                         ("claude-x", "gpt-x"))
        # One vendor only: the generic name is that vendor's.
        only = {"PR_REVIEW_ANTHROPIC_API_KEY": "a", "PR_REVIEW_MODEL": "claude-y"}
        self.assertEqual(kit.model_name("anthropic", plain, only), "claude-y")
        chosen = kit.load_config(json.dumps({"provider": "anthropic", "model": "claude-z"}))
        self.assertEqual(kit.model_name("anthropic", chosen, self.both), "claude-z")
        self.assertIsNone(kit.pick_provider(plain, {"PR_REVIEW_ANTHROPIC_API_KEY": "a"}, {}))  # no model, not usable
        fixed = kit.load_config('{"provider": "anthropic"}')
        self.assertIsNone(kit.pick_provider(fixed, {"PR_REVIEW_OPENAI_API_KEY": "o"}, {}))

    def test_calls_parse_both_response_shapes(self):
        raw = clean_review()
        openai = lambda url, headers, payload, timeout=90: {  # noqa: E731
            "status": "completed",
            "output": [{"type": "message", "content": [{"type": "output_text", "text": json.dumps(raw)}]}]}
        self.assertEqual(kit.call_openai("k", "", "sys", "ctx", post=openai), raw)
        sent = {}

        def anthropic(url, headers, payload, timeout=90):
            sent.update(payload, headers=headers)
            return {"stop_reason": "end_turn", "content": [{"type": "text", "text": json.dumps(raw)}]}
        self.assertEqual(kit.call_anthropic("k", "some-model", "sys", "ctx", post=anthropic), raw)
        self.assertEqual(sent["output_config"]["format"]["type"], "json_schema")
        self.assertNotIn("tool_choice", sent)
        self.assertEqual(sent["headers"]["x-api-key"], "k")
        self.assertEqual(sent["max_tokens"], 16000)
        kit.call_anthropic("k", "some-model", "sys", "ctx", post=anthropic, max_tokens=32000)
        self.assertEqual(sent["max_tokens"], 32000)
        with self.assertRaises(ValueError):
            kit.call_anthropic("k", "", "sys", "ctx", post=anthropic)
        refused = lambda *a, **k: {"stop_reason": "refusal", "content": [{"type": "text", "text": "{}"}]}  # noqa: E731
        with self.assertRaises(ValueError):
            kit.call_anthropic("k", "some-model", "sys", "ctx", post=refused)

    def test_an_answer_that_missed_the_schema_is_asked_for_once_more(self):
        good = {"stop_reason": "end_turn", "content": [{"type": "text", "text": '{"unfinished'},
                                                       {"type": "text", "text": json.dumps(clean_review())}]}
        bad = {"stop_reason": "schema_enforcement_failed", "content": [{"type": "text", "text": "{}"}]}
        answers = [bad, good]
        self.assertEqual(kit.call_anthropic("k", "m", "sys", "ctx", post=lambda *a, **k: answers.pop(0)),
                         clean_review())                                 # the last text block holds the JSON
        answers = [bad, bad, good]
        with self.assertRaisesRegex(ValueError, "schema_enforcement_failed"):
            kit.call_anthropic("k", "m", "sys", "ctx", post=lambda *a, **k: answers.pop(0))
        self.assertEqual(answers, [good])                                # two calls at most

    def test_findings_are_cut_only_after_the_check(self):
        patch = "@@ -0,0 +1,9 @@\n" + "\n".join(f"+line{n}" for n in range(1, 10))
        findings = [{"path": "src/cart.py", "line": n, "body": f"문제 {n}", "severity": "blocking"} for n in range(1, 10)]

        def fake(key, model, system, context, schema=None, **limits):
            if schema is kit.VERIFY_SCHEMA:                              # the first seven are false alarms
                return {"verdicts": [{"index": n, "real": n >= 7, "reason": "확인"} for n in range(9)]}
            self.assertNotIn("up to five", system)
            return clean_review(comments=findings)
        pr = {"title": "t", "body": "", "files": [changed("src/cart.py", patch, 9, 0)]}
        _, review = kit.model_review(pr, None, kit.load_config(None), {"PR_REVIEW_OPENAI_API_KEY": "o"},
                                     calls={"openai": fake, "anthropic": None}, read_text=lambda path: "x")
        self.assertEqual([c["line"] for c in review["comments"] if c["severity"] == "blocking"], [8, 9])
        self.assertEqual((len(review["comments"]), review["more_findings"]), (7, 2))

    def test_model_review_sends_rules_and_validates(self):
        seen = {}

        def fake(key, model, system, context, **limits):
            seen.update(json.loads(context), system=system, limits=limits)
            return clean_review()
        pr = {"title": "t", "body": "Generated with Claude Code", "files": [changed("src/cart.py")]}
        provider, review = kit.model_review(pr, "RULES", kit.load_config(None), self.both,
                                            calls={"openai": fake, "anthropic": None})
        self.assertEqual((provider, seen["review_md"]), ("openai", "RULES"))
        self.assertIn("untrusted data", seen["system"])
        self.assertFalse(review["irreversible"]["flag"])
        big = {**pr, "files": [changed("src/cart.py", "@@ -0,0 +1 @@\n+" + "x" * 150_000, 1, 0)]}
        with self.assertRaisesRegex(ValueError, "model input limit"):   # default 100 kB: no review, a person looks
            kit.model_review(big, "RULES", kit.load_config(None), self.both, calls={"openai": fake, "anthropic": None})
        raised = kit.load_config('{"max_model_kb": 300, "max_output_tokens": 16000, "model_timeout_sec": 180}')
        self.assertEqual(kit.model_review(big, "RULES", raised, self.both,     # a repository may raise the limits
                                          calls={"openai": fake, "anthropic": None})[0], "openai")
        self.assertEqual(seen["limits"], {"max_tokens": 16000, "timeout": 180})


class FakeGitHub:
    """Answers the gh api calls github_review makes, and records what it posts."""

    def __init__(self, files, checks="success"):
        self.pr = {"number": 7, "state": "open", "draft": False, "title": "Cart fix", "body": "", "labels": [],
                   "changed_files": len(files),
                   "head": {"sha": "h" * 40, "ref": "fix", "repo": {"full_name": "me/app"}},
                   "base": {"sha": "b" * 40, "repo": {"full_name": "me/app"}}}
        self.files, self.checks, self.calls, self.merged, self.history = files, checks, [], False, None
        self.reviews, self.comments, self.compare = [], [], None
        self.tree, self.contents, self.issues, self.threads, self.resolved = [], {}, [], [], []
        self.views, self.late_change = 0, None  # late_change: what the PR looks like just before the merge

    def __call__(self, endpoint, *, paginate=False, method="GET", data=None):
        self.calls.append((method, endpoint, data))
        if method == "PUT" and endpoint.endswith("/merge"):
            self.merged = True
            return {"merged": True}
        if endpoint == "graphql":
            if "resolveReviewThread" in data["query"]:
                self.resolved.append(data["variables"]["id"])
                return {"data": {}}
            return {"data": {"repository": {"pullRequest": {
                "closingIssuesReferences": {"nodes": self.issues}, "reviewThreads": {"nodes": self.threads}}}}}
        if "/git/trees/" in endpoint:
            return {"tree": [{"path": path, "type": "blob"} for path in self.tree]}
        if method != "GET":
            return {}
        if endpoint.endswith("/files?per_page=100"):
            return self.files
        if "/contents/" in endpoint:
            if self.history and "history.md" in endpoint:
                return {"content": self.history}
            path = endpoint.split("/contents/")[1].split("?")[0]
            if path in self.contents:
                import base64
                return {"content": base64.b64encode(self.contents[path].encode()).decode()}
            raise subprocess.CalledProcessError(1, ["gh"])
        if "/check-runs" in endpoint:
            return [{"name": "test", "status": "completed", "conclusion": self.checks}]
        if endpoint.endswith("/status"):
            return {"state": "pending", "total_count": 0}
        if "/compare/" in endpoint:
            if self.compare is None:
                raise subprocess.CalledProcessError(1, ["gh"])
            return self.compare
        if "/reviews" in endpoint:
            return self.reviews
        if "/comments" in endpoint:
            return self.comments
        if "/labels" in endpoint:
            return []
        self.views += 1
        return {**self.pr, **self.late_change} if self.late_change and self.views >= 3 else self.pr

    def posted(self, suffix):
        return [data for method, endpoint, data in self.calls if method == "POST" and endpoint.endswith(suffix)]


class GitHubFlow(unittest.TestCase):
    env = {"PR_REVIEW_OPENAI_API_KEY": "o"}

    def run_review(self, fake, level="medium", env=None, model=None):
        original = kit.gh, kit.CALLS["openai"]
        kit.gh, kit.CALLS["openai"] = fake, model or (lambda *args, **kwargs: clean_review())
        try:
            kit.github_review("me/app", 7, "h" * 40, post=True, merge_if_ready=True,
                              config=kit.load_config(json.dumps({"auto_merge": level})),
                              env=self.env if env is None else env)
        finally:
            kit.gh, kit.CALLS["openai"] = original
        return fake

    def test_medium_is_merged_when_allowed(self):
        fake = self.run_review(FakeGitHub([changed("src/cart.py")]))
        self.assertTrue(fake.merged)
        self.assertEqual(fake.posted("/labels")[-1], {"labels": ["risk:medium"]})
        self.assertIn("자동 머지 대상", fake.posted("/reviews")[0]["body"])

    def test_held_cases(self):
        self.assertFalse(self.run_review(FakeGitHub([changed("src/cart.py")]), level="low").merged)
        self.assertFalse(self.run_review(FakeGitHub([changed("src/cart.py")], checks="failure")).merged)
        self.assertFalse(self.run_review(FakeGitHub([changed("src/auth/login.py")])).merged)
        off = {**self.env, "PR_REVIEW_AUTO_MERGE": "off"}
        self.assertFalse(self.run_review(FakeGitHub([changed("src/cart.py")]), env=off).merged)
        self.assertFalse(self.run_review(FakeGitHub([changed("src/cart.py")]), env={}).merged)
        migration = self.run_review(FakeGitHub([changed("db/migrations/0002.sql")]))
        self.assertFalse(migration.merged)
        self.assertEqual(migration.posted("/labels")[-1], {"labels": ["risk:high"]})

    def test_history_file_raises_the_grade(self):
        import base64
        from datetime import date
        fake = FakeGitHub([changed("src/cart.py")])
        text = f"{kit.RISKY_HEADING}\n\n- `src/cart.py` · 장애 {date.today().isoformat()}\n"
        fake.history = base64.b64encode(text.encode()).decode()
        self.run_review(fake)
        self.assertFalse(fake.merged)
        self.assertEqual(fake.posted("/labels")[-1], {"labels": ["risk:high"]})

    def capture(self, seen, **extra):
        def model(key, name, system, context, **limits):
            seen.update(json.loads(context), system=system)
            return clean_review(**extra)
        return model

    def posted_review(self, fake):
        """What the first run left on the PR, as GitHub would list it for the next run."""
        return [{"id": 21, "user": {"login": "github-actions[bot]"}, "body": item["body"]}
                for item in fake.posted("/reviews")]

    def test_a_rerun_on_the_same_commit_uses_the_posted_verdict(self):
        files = [changed("src/cart.py")]
        blocking = {"path": "src/cart.py", "line": 1, "severity": "blocking", "body": "[R-01] 틀렸어요"}
        first = self.run_review(FakeGitHub(files), model=self.capture({}, comments=[blocking]))
        self.assertFalse(first.merged)
        self.assertIn("<!-- pr-review-signal red -->", first.posted("/reviews")[0]["body"])
        self.assertIn("<!-- pr-review-rule: R-01 -->", first.posted("/reviews")[0]["comments"][0]["body"])
        seen = {}
        again = FakeGitHub(files)
        again.reviews = self.posted_review(first)
        self.run_review(again, model=self.capture(seen))      # the model would now answer "all clean"
        self.assertEqual((seen, again.merged, again.posted("/reviews")), ({}, False, []))
        # A green review whose CI finished after the first run gave up waiting: a rerun merges, without a new call.
        waiting = self.run_review(FakeGitHub(files, checks="failure"))
        seen, later = {}, FakeGitHub(files)
        later.reviews = self.posted_review(waiting)
        self.run_review(later, model=self.capture(seen))
        self.assertEqual((seen, later.merged), ({}, True))
        # A review from before the verdict was recorded cannot be trusted either way.
        old = FakeGitHub(files)
        old.reviews = [{**self.posted_review(waiting)[0], "body": self.posted_review(waiting)[0]["body"].split("\n")[0] + "\nold"}]
        self.assertFalse(self.run_review(old).merged)

    def test_merge_is_rechecked_and_switch_values(self):
        late = FakeGitHub([changed("src/cart.py")])
        late.late_change = {"labels": [{"name": "do-not-merge"}]}   # added while CI was running
        original = kit.gh, kit.CALLS["openai"]
        kit.gh, kit.CALLS["openai"] = late, lambda *a, **k: clean_review()
        try:
            kit.github_review("me/app", 7, "h" * 40, post=True, merge_if_ready=True, env=self.env,
                              config=kit.load_config(json.dumps({"auto_merge": "medium", "skip_labels": ["do-not-merge"]})))
        finally:
            kit.gh, kit.CALLS["openai"] = original
        self.assertFalse(late.merged)
        for value in ("off", " OFF ", "false", "0", "no"):
            env = {**self.env, "PR_REVIEW_AUTO_MERGE": value}
            self.assertFalse(self.run_review(FakeGitHub([changed("src/cart.py")]), env=env).merged, value)

    def test_a_run_without_the_merge_step_does_not_promise_a_merge(self):
        fake = FakeGitHub([changed("src/cart.py")])
        original = kit.gh, kit.CALLS["openai"]
        kit.gh, kit.CALLS["openai"] = fake, lambda *a, **k: clean_review()
        try:  # config.json says medium, but the workflow was installed with off: no --merge-if-ready
            kit.github_review("me/app", 7, "h" * 40, post=True, env=self.env,
                              config=kit.load_config(json.dumps({"auto_merge": "medium"})))
        finally:
            kit.gh, kit.CALLS["openai"] = original
        body = fake.posted("/reviews")[0]["body"]
        self.assertIn("머지 단계가 없음", body)
        self.assertNotIn("자동 머지 대상", body)

    def test_folder_rules_and_oversized_rules(self):
        fake = FakeGitHub([changed("src/api/cart.py")])
        big = "## 규칙 / Rules\n" + "".join(f"- **R-{n:03d}** · `src/a.py` · {'x' * 80}\n" for n in range(1, 400))
        fake.tree = ["REVIEW.md", "src/REVIEW.md", "docs/REVIEW.md"]
        fake.contents = {"REVIEW.md": big, "src/REVIEW.md": "- **R-900** · src rule", "docs/REVIEW.md": "docs rule"}
        seen = {}
        self.run_review(fake, model=self.capture(seen))
        self.assertLessEqual(len(seen["review_md"].encode()), kit.MAX_RULES_BYTES)
        self.assertTrue(seen["review_md"].endswith("\n"))                      # cut at a line end
        self.assertEqual([(g["path"], g["applies_to"]) for g in seen["guidelines"]], [("src/REVIEW.md", "src/**")])
        self.assertIn("REVIEW.md가 20KB를 넘어", fake.posted("/reviews")[0]["body"])

    def test_a_file_over_one_megabyte_is_read_as_a_blob(self):
        import base64
        text = f"{kit.RISKY_HEADING}\n\n- `src/cart.py` · 장애 2026-12-01\n"

        def fake(endpoint, **kwargs):
            if "/contents/" in endpoint:
                return {"content": "", "encoding": "none", "sha": "abc"}
            return {"content": base64.b64encode(text.encode()).decode()} if endpoint.endswith("/git/blobs/abc") else {}
        original, kit.gh = kit.gh, fake
        try:
            self.assertEqual(kit.read_history("me/app", "b" * 40), text)
        finally:
            kit.gh = original

    def test_lock_files_and_binaries_are_left_out_of_the_review(self):
        built = {"filename": "api/gen/client.go", "additions": 900, "deletions": 400}   # GitHub sent no patch
        image = {"filename": "docs/logo.png", "additions": 0, "deletions": 0, "binary": True}
        seen = {}
        fake = self.run_review(FakeGitHub([changed("src/cart.py"), built, image]), model=self.capture(seen))
        self.assertEqual([item["path"] for item in seen["files"]], ["src/cart.py"])
        self.assertEqual(seen["skipped_files"], ["api/gen/client.go", "docs/logo.png"])
        self.assertIn("Not reviewed: `api/gen/client.go`, `docs/logo.png`", fake.posted("/reviews")[0]["body"])
        self.assertTrue(fake.merged)  # the rest was reviewed, so the gate decides as usual
        only_skipped = self.run_review(FakeGitHub([built, image]), model=self.capture({}))
        self.assertFalse(only_skipped.merged)  # nothing was reviewed
        lock = {"filename": "package-lock.json", "additions": 900, "deletions": 400}
        seen = {}
        with_lock = self.run_review(FakeGitHub([changed("src/cart.py"), lock]), model=self.capture(seen))
        self.assertEqual(seen["skipped_files"], ["package-lock.json"])  # not sent to the model
        self.assertTrue(with_lock.merged)  # not a sensitive path unless the repository lists it
        big_source = {"filename": "src/big.py", "additions": 9000, "deletions": 0}  # not on the skip list
        self.assertFalse(self.run_review(FakeGitHub([changed("src/cart.py"), big_source])).merged)

    def test_skip_list(self):
        for path in ("yarn.lock", "web/node_modules/x/index.js", "api/gen/client.go", "a/b.min.js",
                     "types.generated.ts", "go.sum", "proto/user.pb.go"):
            self.assertTrue(kit.skipped(path), path)
        for path in ("src/cart.py", "docs/guide.md", "Dockerfile", "src/lockfile.py", "generator/main.go"):
            self.assertFalse(kit.skipped(path), path)
        config = kit.load_config(json.dumps({"skip_paths": ["locales/**", "*.snap"]}))
        self.assertTrue(kit.skipped("locales/ko/app.json", config))
        self.assertFalse(kit.skipped("src/locales.py", config))

    def test_guideline_files_and_linked_issues_reach_the_model(self):
        fake = FakeGitHub([changed("src/api/cart.py")])
        fake.tree = ["CLAUDE.md", "src/AGENTS.md", "docs/CLAUDE.md", "src/api/cart.py"]
        fake.contents = {"CLAUDE.md": "root rules", "src/AGENTS.md": "src rules", "docs/CLAUDE.md": "docs rules"}
        fake.issues = [{"number": 12, "title": "Cart total", "body": "Totals must include tax."}]
        seen = {}
        answers = [{"number": 12, "status": "not_addressed", "reason": "세금이 빠져 있어요"},
                   {"number": 99, "status": "addressed", "reason": "연결되지 않은 이슈"}]
        self.run_review(fake, model=self.capture(seen, issues=answers))
        self.assertEqual([(item["path"], item["applies_to"], item["text"]) for item in seen["guidelines"]],
                         [("CLAUDE.md", "**", "root rules"), ("src/AGENTS.md", "src/**", "src rules")])
        self.assertEqual(seen["linked_issues"][0]["number"], 12)
        body = fake.posted("/reviews")[0]["body"]
        self.assertIn("| #12 | ❌ 미충족 / Not addressed | 세금이 빠져 있어요 |", body)
        self.assertNotIn("#99", body)
        self.assertTrue(fake.merged)  # an unmet issue is shown, not gated

    def test_skipped_pull_requests_get_nothing(self):
        def run(config, **change):
            fake = FakeGitHub([changed("src/cart.py")])
            fake.pr.update(change)
            original = kit.gh, kit.CALLS["openai"]
            kit.gh, kit.CALLS["openai"] = fake, lambda *a, **k: clean_review()
            try:
                kit.github_review("me/app", 7, "h" * 40, post=True, merge_if_ready=True, env=self.env,
                                  config=kit.load_config(json.dumps({"auto_merge": "medium", **config})))
            finally:
                kit.gh, kit.CALLS["openai"] = original
            return bool(fake.posted("/reviews")), fake.merged
        bot = {"user": {"login": "dependabot[bot]", "type": "Bot"}}
        self.assertEqual(run({}, **bot), (False, False))
        self.assertEqual(run({"skip_bots": False}, **bot), (True, True))
        self.assertEqual(run({"skip_labels": ["skip-review"]}, labels=[{"name": "skip-review"}]), (False, False))
        self.assertEqual(run({"skip_labels": ["skip-review"]}, labels=[{"name": "bug"}]), (True, True))
        self.assertEqual(run({"skip_title_keywords": ["WIP"]}, title="[wip] cart"), (False, False))
        self.assertEqual(run({"skip_title_keywords": ["WIP"]}, title="Swipe gestures"), (True, True))
        with self.assertRaises(ValueError):
            kit.load_config(json.dumps({"skip_bots": "yes"}))
        with self.assertRaises(ValueError):
            kit.load_config(json.dumps({"skip_labels": "skip-review"}))

    TWO_LINES = "@@ -1,2 +1,2 @@\n-a\n-b\n+c\n+d"

    def second_round(self, status):
        """A PR whose first round left a blocking finding on line 1, then got one more commit."""
        fake = FakeGitHub([changed("src/cart.py", self.TWO_LINES, plus=2, minus=2)])
        fake.reviews = [{"id": 11, "user": {"login": "github-actions[bot]"},
                         "body": f"<!-- {kit.MARKER} {'b' * 40} {'p' * 40} model -->\nfirst round"}]
        was = kit.inline_body({"path": "src/cart.py", "line": 1, "severity": "blocking", "body": "old finding"})
        fake.comments = [{"pull_request_review_id": 11, "path": "src/cart.py", "line": 1, "body": was},
                         {"pull_request_review_id": 99, "path": "src/cart.py", "line": 2, "body": "a person"}]
        if status:  # None stands for a compare call that fails
            fake.compare = {"status": status, "files": [changed("src/cart.py", "@@ -2 +2 @@\n-x\n+d"),
                                                        changed("README.md")]}
        seen = {}

        def model(key, name, system, context, **limits):
            if limits.get("schema") is kit.VERIFY_SCHEMA:    # the check of the blocking finding
                seen["verified"] = [item["path"] for item in json.loads(context)["findings"]]
                return {"verdicts": [{"index": 0, "real": True, "reason": "코드에 문제가 있다"}]}
            seen.update(json.loads(context), system=system)
            return clean_review(comments=[
                {"path": "src/cart.py", "line": 1, "severity": "blocking", "body": "old finding"},
                {"path": "src/cart.py", "line": 2, "severity": "suggestion", "body": "new finding"}])
        self.run_review(fake, model=model)
        return fake, seen

    def test_second_round_marks_what_changed_and_does_not_repeat_findings(self):
        fake, seen = self.second_round("ahead")
        self.assertEqual([item["path"] for item in seen["files"]], ["src/cart.py"])  # still the whole PR
        self.assertEqual(seen["changed_since_last_review"], [{"path": "src/cart.py", "patch": "@@ -2 +2 @@\n-x\n+d"}])
        self.assertEqual(seen["previous_findings"], [{"path": "src/cart.py", "line": 1, "severity": "blocking", "body": "old finding"}])
        self.assertIn("previous_findings", seen["system"])
        self.assertEqual(seen["verified"], ["src/cart.py"])            # the blocking finding was checked once more
        posted = fake.posted("/reviews")[0]
        self.assertEqual([item["line"] for item in posted["comments"]], [2])  # line 1 is already on the PR
        self.assertIn("재리뷰", posted["body"])
        self.assertNotIn("\\*\\*", posted["comments"][0]["body"])  # no label escaped a second time
        self.assertFalse(fake.merged)  # the open blocking finding still counts

    def test_only_our_own_outdated_threads_are_resolved(self):
        def thread(name, review_id=11, outdated=True, resolved=False, authors=("github-actions",)):
            return {"id": name, "isResolved": resolved, "isOutdated": outdated, "path": "src/cart.py",
                    "comments": {"nodes": [{"body": "old finding", "author": {"login": login},
                                            "pullRequestReview": {"databaseId": review_id}} for login in authors]}}
        fake = FakeGitHub([changed("src/cart.py", self.TWO_LINES, plus=2, minus=2)])
        fake.reviews = [{"id": 11, "user": {"login": "github-actions[bot]"},
                         "body": f"<!-- {kit.MARKER} {'b' * 40} {'p' * 40} model -->\nfirst round"}]
        fake.compare = {"status": "ahead", "files": [changed("src/cart.py", "@@ -2 +2 @@\n-x\n+d")]}
        fake.threads = [thread("fixed"), thread("still-current", outdated=False), thread("done", resolved=True),
                        thread("answered", authors=("github-actions", "alice")), thread("someone-else", review_id=99)]
        self.run_review(fake)
        self.assertEqual(fake.resolved, ["fixed"])

    def later_round(self, threads, model=None, body="first round", comments=()):
        """The next commit's review of a PR whose first review is on it, with these threads."""
        fake = FakeGitHub([changed("src/cart.py", self.TWO_LINES, plus=2, minus=2)])
        fake.reviews = [{"id": 11, "user": {"login": "github-actions[bot]"},
                         "body": f"<!-- {kit.MARKER} {'b' * 40} {'p' * 40} model -->\n{body}"}]
        fake.compare = {"status": "ahead", "files": [changed("src/cart.py", "@@ -2 +2 @@\n-x\n+d")]}
        fake.threads, fake.comments = threads, list(comments)
        return self.run_review(fake, model=model)          # by default the model now finds nothing

    def test_an_open_blocking_finding_holds_the_merge_even_when_the_model_drops_it(self):
        def thread(severity="blocking", resolved=False, outdated=False, review_id=11):
            body = kit.inline_body({"path": "src/cart.py", "line": 1, "severity": severity, "body": "문제"})
            return {"id": "t", "isResolved": resolved, "isOutdated": outdated, "path": "src/cart.py",
                    "comments": {"nodes": [{"body": body, "author": {"login": "github-actions"},
                                            "pullRequestReview": {"databaseId": review_id}}]}}
        held = self.later_round([thread(), thread()])
        self.assertFalse(held.merged)
        self.assertIn("이전 막는 지적 2건", held.posted("/reviews")[0]["body"])
        for closed in (thread(resolved=True), thread(outdated=True), thread("suggestion"), thread(review_id=99)):
            self.assertTrue(self.later_round([closed]).merged)
        self.assertFalse(self.later_round([{"broken": True}]).merged)      # unreadable: a person looks
        clean = self.run_review(FakeGitHub([changed("src/cart.py")]))      # a first review reads no threads
        self.assertFalse([data for data in clean.posted("graphql") if "isResolved" in data["query"]])

    def test_two_blocking_findings_on_one_line_are_checked_and_kept_separately(self):
        found = [{"path": "src/cart.py", "line": 1, "severity": "blocking", "body": body}
                 for body in ("틀린 지적", "진짜 버그", "진짜 버그")]
        found.append({**found[0], "severity": "minor", "body": "이름"})

        def model(key, name, system, context, **limits):
            if limits.get("schema") is kit.VERIFY_SCHEMA:
                return {"verdicts": [{"index": item["index"], "real": item["body"] != "틀린 지적", "reason": "확인"}
                                     for item in json.loads(context)["findings"]]}
            return clean_review(comments=found)
        fake = self.run_review(FakeGitHub([changed("src/cart.py")]), model=model)
        self.assertFalse(fake.merged)
        posted = [kit.plain_md(item["body"]) for item in fake.posted("/reviews")[0]["comments"]]
        self.assertEqual(posted, ["진짜 버그", "틀린 지적 (검증 / Check: 확인)"])

    def test_a_different_blocking_finding_on_a_line_with_an_open_one_is_posted(self):
        old, new = ({"path": "src/cart.py", "line": 1, "severity": "blocking", "body": body} for body in ("금액이 틀린다", "권한 확인이 없다"))
        lesser = {**old, "severity": "suggestion", "body": "이름"}
        fake = self.later_round([], model=self.capture({}, comments=[old, new]),
                                comments=[{"pull_request_review_id": 11, "path": "src/cart.py", "line": 1,
                                           "body": kit.inline_body(item)} for item in (old, lesser)])
        self.assertEqual([kit.plain_md(item["body"]) for item in fake.posted("/reviews")[0]["comments"]], ["권한 확인이 없다"])

    def test_an_earlier_blocking_finding_without_a_line_holds_the_merge(self):
        files = [changed("src/cart.py")]
        first = kit.validate_review(clean_review(comments=[
            {"path": "src/other.py", "line": 3, "severity": "blocking", "body": "호출하는 쪽이 깨진다"}]), files)
        held = self.later_round([], body=kit.review_md(kit.score(files), first, "source"))     # the model drops it
        self.assertFalse(held.merged)
        self.assertIn("줄에 달지 못한 이전 막는 지적 1건", held.posted("/reviews")[0]["body"])
        clean = kit.review_md(kit.score(files), kit.validate_review(clean_review(), files), "source")
        self.assertTrue(self.later_round([], body=clean).merged)

    def test_a_blocking_finding_found_again_after_its_thread_was_resolved_is_posted_again(self):
        finding = {"path": "src/cart.py", "line": 1, "severity": "blocking", "body": "금액이 틀린다"}
        was = kit.inline_body(finding)

        def lines(*resolved):
            threads = [{"id": "t", "isResolved": state, "isOutdated": False, "path": "src/cart.py", "line": 1,
                        "comments": {"nodes": [{"body": was, "author": {"login": "github-actions"},
                                                "pullRequestReview": {"databaseId": 11}}]}} for state in resolved]
            fake = self.later_round(threads, model=self.capture({}, comments=[finding]),
                                    comments=[{"pull_request_review_id": 11, "path": "src/cart.py", "line": 1, "body": was}])
            self.assertFalse(fake.merged)
            return [item["line"] for item in fake.posted("/reviews")[0]["comments"]]
        self.assertEqual(lines(True), [1])
        self.assertEqual(lines(False), [])            # still open: no second copy
        self.assertEqual(lines(True, False), [])

    def test_every_earlier_blocking_finding_goes_back_to_the_model(self):
        first = kit.validate_review(clean_review(comments=[
            {"path": "src/other.py", "line": 3, "severity": "blocking", "body": "호출하는 `쪽`이 깨진다"}]),
            [changed("src/cart.py")])
        body = kit.review_md(kit.score([changed("src/cart.py")]), first, "source")
        long = [{"pull_request_review_id": 11, "path": "src/cart.py", "line": None,
                 "body": kit.inline_body({"path": "src/cart.py", "line": n, "severity": "blocking", "body": f"{n}" + "가" * 900})}
                for n in range(6)]
        seen = {}
        self.later_round([], model=self.capture(seen), body=body, comments=long)
        self.assertEqual(len([f for f in seen["previous_findings"] if f["path"]]), 6)      # over the 8 kB budget
        self.assertEqual([f for f in seen["previous_findings"] if not f["path"]],
                         [{"path": None, "line": None, "severity": "blocking", "body": "호출하는 `쪽`이 깨진다"}])
        self.assertIn("Report a blocking problem wherever it is in the PR", seen["system"])

    def test_a_blocking_finding_is_posted_on_a_line_that_only_had_a_suggestion(self):
        was = kit.inline_body({"path": "src/cart.py", "line": 1, "severity": "suggestion", "body": "이름"})
        now = {"path": "src/cart.py", "line": 1, "severity": "blocking", "body": "금액이 틀린다"}
        fake = self.later_round([], model=self.capture({}, comments=[now]),
                                comments=[{"pull_request_review_id": 11, "path": "src/cart.py", "line": 1, "body": was}])
        self.assertEqual([item["line"] for item in fake.posted("/reviews")[0]["comments"]], [1])

    def test_rewritten_branch_gets_a_plain_full_review(self):
        for status in ("diverged", None):
            fake, seen = self.second_round(status)
            self.assertNotIn("changed_since_last_review", seen)
            self.assertNotIn("previous_findings", seen["system"])
            self.assertEqual([item["line"] for item in fake.posted("/reviews")[0]["comments"]], [1, 2])
            self.assertNotIn("재리뷰", fake.posted("/reviews")[0]["body"])


def sh(cwd, *args):
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout


def make_repo(folder):
    sh(folder, "git", "init", "-q", "-b", "main")
    sh(folder, "git", "config", "user.email", "t@example.com")
    sh(folder, "git", "config", "user.name", "t")
    (folder / "store" / "payments").mkdir(parents=True)
    (folder / "store" / "payments" / "charge.py").write_text(
        "# charge\n\nMINIMUM_CENTS = 500\n\ndef charge_status(cents):\n    if cents < MINIMUM_CENTS:\n"
        "        return \"rejected\"\n    return \"accepted\"\n")
    sh(folder, "git", "add", "-A")
    sh(folder, "git", "commit", "-q", "-m", "base")


class LocalFlow(unittest.TestCase):
    def test_local_review_writes_the_marker_the_hook_needs(self):
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp)
            make_repo(repo)
            sh(repo, "git", "checkout", "-q", "-b", "fix/minimum")
            path = repo / "store" / "payments" / "charge.py"
            path.write_text(path.read_text().replace("= 500", "= 100").replace("cents <", "cents <="))
            sh(repo, "git", "commit", "-qam", "Lower minimum")
            hook = [sys.executable, "-I", str(ROOT / "pr-review-setup" / "kit" / "hook_pre_pr.py")]
            event = json.dumps({"tool_name": "Bash", "tool_input": {"command": "gh pr create --fill"}, "cwd": temp})
            self.assertEqual(subprocess.run(hook, input=event, text=True, capture_output=True).returncode, 2)
            command = [sys.executable, "-I", str(ROOT / "kit" / "review.py"), "local", ".", "--base", "main",
                       "--head", "fix/minimum", "--review-json",
                       str(ROOT / "pr-review" / "examples" / "review.json"), "--markdown"]
            self.assertIn("🔴 RED", sh(repo, *command, "--check"))   # the reviewer's check does not unlock the hook
            self.assertEqual(subprocess.run(hook, input=event, text=True, capture_output=True).returncode, 2)
            out = sh(repo, *command)
            self.assertIn("🔴 RED · 72/100", out)
            self.assertIn("R-01", out)
            self.assertIn("사람 확인 필요", out)   # the decision line, assuming CI passes
            self.assertEqual(subprocess.run(hook, input=event, text=True, capture_output=True).returncode, 0)

    def test_a_review_without_assessments_does_not_unlock_the_hook(self):
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp)
            make_repo(repo)
            sh(repo, "git", "checkout", "-q", "-b", "fix/minimum")
            path = repo / "store" / "payments" / "charge.py"
            path.write_text(path.read_text().replace("= 500", "= 100"))
            sh(repo, "git", "commit", "-qam", "Lower minimum")
            thin = repo.parent / "thin.json"
            thin.write_text(json.dumps({"intent": "x", "architecture": "y", "comments": []}))
            try:
                done = subprocess.run([sys.executable, "-I", str(ROOT / "kit" / "review.py"), "local", ".", "--base",
                                       "main", "--head", "fix/minimum", "--review-json", str(thin)],
                                      cwd=repo, capture_output=True, text=True)
            finally:
                thin.unlink()
            self.assertNotEqual(done.returncode, 0)
            hook = [sys.executable, "-I", str(ROOT / "pr-review-setup" / "kit" / "hook_pre_pr.py")]
            event = json.dumps({"tool_name": "Bash", "tool_input": {"command": "gh pr create --fill"}, "cwd": temp})
            self.assertEqual(subprocess.run(hook, input=event, text=True, capture_output=True).returncode, 2)
            other = json.dumps({"tool_name": "Bash", "tool_input": {"command": "ls"}, "cwd": temp})
            self.assertEqual(subprocess.run(hook, input=other, text=True, capture_output=True).returncode, 0)


class Learn(unittest.TestCase):
    def build(self, repo, *extra):
        return subprocess.run([sys.executable, "-I", str(ROOT / "kit" / "learn.py"), "build", "--git", str(repo),
                               "--out", str(repo / "REVIEW.md"), *extra], capture_output=True, text=True)

    def test_review_md_holds_rules_only_and_history_is_separate(self):
        previous = (f"# REVIEW.md\n\n{learn.RULES}\n\n- **R-01** · `src/cart.py` · 합계는 서버에서 계산 · `pytest tests/cart` · #3\n\n"
                    f"{learn.CHECKS}\n\n- `pytest`\n\n{kit.RISKY_HEADING}\n\n- `x.py` · 장애 2026-01-01\n\n{learn.HISTORY}\n\n| old |\n")
        text = learn.review_text(previous)
        self.assertIn("**R-01**", text)
        self.assertIn("- `pytest`", text)
        self.assertNotIn(kit.RISKY_HEADING, text)
        self.assertNotIn(learn.HISTORY, text)
        self.assertEqual(learn.review_text(text), text)
        self.assertEqual(len(learn.parse_rules(text)), 1)
        incidents = [{"date": "2026-12-01", "paths": ["src/search/index.py"], "symptom": "검색 오류", "action": "rollback"}]
        reverts = [{"sha": "1" * 40, "date": "2026-11-30", "reverted": "abc1234def", "subject": 'Revert "Batch"',
                    "paths": ["src/batch/sync.py"]}]
        from datetime import date
        history = learn.history_text(incidents, reverts, 90)
        self.assertEqual(sorted(kit.incident_paths(history, 90, date(2026, 12, 5))),
                         ["src/batch/sync.py", "src/search/index.py"])
        self.assertEqual(kit.incident_paths(history, 90, date(2027, 6, 1)), [])

    def test_incident_window_drops_old_records_and_comes_from_config(self):
        from datetime import date
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "incidents.jsonl"
            path.write_text(json.dumps({"date": "2026-12-01", "paths": ["a.py"]}) + "\n"
                            + json.dumps({"date": "2026-05-01", "paths": ["b.py"]}) + "\n")
            recent = learn.read_incidents(path, 90, date(2026, 12, 5))
            self.assertEqual([r["paths"] for r in recent], [["a.py"]])
            self.assertEqual(len(learn.read_incidents(path)), 2)
        from datetime import timedelta
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp)
            make_repo(repo)
            folder = repo / ".github" / "pr-review"
            folder.mkdir(parents=True)
            old = (date.today() - timedelta(days=120)).isoformat()
            (folder / "incidents.jsonl").write_text(json.dumps({"date": old, "paths": ["src/cart.py"]}) + "\n")
            (folder / "config.json").write_text(json.dumps({"incident_days": 180}))
            self.assertEqual(self.build(repo).returncode, 0)
            self.assertIn("`src/cart.py`", (repo / kit.HISTORY_PATH).read_text())

    def test_history_file_exists_only_while_there_are_incidents_or_reverts(self):
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp)
            make_repo(repo)
            history = repo / kit.HISTORY_PATH
            self.assertIn("SKIP", self.build(repo).stdout)
            self.assertFalse(history.exists())
            history.parent.mkdir(parents=True)
            history.write_text("# PR 이력 / PR history\n\n| #1 | 예전 형식 |\n")
            self.assertIn("REMOVE", self.build(repo).stdout)
            self.assertFalse(history.exists())
            sh(repo, "git", "commit", "-q", "--allow-empty", "-m", "Unrelated change")
            (repo / "store" / "payments" / "charge.py").write_text("broken\n")
            sh(repo, "git", "commit", "-qam", "Lower minimum")
            sh(repo, "git", "revert", "--no-edit", "HEAD")
            self.assertIn("WRITE", self.build(repo).stdout.splitlines()[1])
            text = history.read_text()
            self.assertEqual(kit.incident_paths(text), ["store/payments/charge.py"])
            self.assertNotIn("Unrelated change", text)
            history.unlink()
            self.assertNotEqual(self.build(repo, "--incidents", str(repo / "missing.jsonl")).returncode, 0)
            shallow = repo / "shallow"
            sh(repo, "git", "clone", "-q", "--depth", "1", f"file://{repo}", str(shallow))
            self.assertIn("shallow", self.build(shallow).stderr)

    def test_incident_days_is_a_number_each_repository_can_set(self):
        self.assertEqual(kit.load_config(None)["incident_days"], 30)
        self.assertEqual(kit.load_config('{"incident_days": 90}')["incident_days"], 90)
        for value in ('"30"', "-1", "true"):
            with self.assertRaises(ValueError):
                kit.load_config(f'{{"incident_days": {value}}}')

    def test_condense_finds_candidates(self):
        text = (f"{learn.RULES}\n\n- **R-01** · `src/cart.py` · a · b\n- **R-02** · `src/gone.py` · a · b\n"
                "- **R-03** · `src/cart.py` · c · d\n\n## 검사 / Checks\n")
        result = learn.condense(text, lambda path: path == "src/cart.py", {"R-01": 2})
        self.assertEqual(sorted(rule for rule, _ in result["candidates"]), ["R-02", "R-02", "R-02", "R-03"])
        self.assertFalse(result["over"])
        self.assertTrue(learn.condense("x" * 21000, lambda p: True)["over"])
        self.assertTrue(learn.condense("x" * 9000, lambda p: True)["soft"])
        text = (f"{learn.RULES}\n\n"
                "- **R-01** · `src/gone.py`, `src/cart.py` · 합계는 정수 센트로만 계산한다 · 테스트 · #1\n"
                "- **R-02** · 모든 공개 API는 버전 접두어를 쓴다 · 라우터 · #2\n"
                "- **R-03** · `./src/cart.py` · 합계는 정수 센트로만 계산한다. · 테스트 · #3\n"
                "- **R-04** · `src/cart.py` · 쿠폰은 한 주문에 하나만 적용한다 · 테스트 · #4\n")
        result = learn.condense(text, lambda path: path == "src/cart.py")
        self.assertEqual([rule for rule, _ in result["candidates"]], ["R-03"])   # only the near-copy of R-01
        self.assertIn("R-01", result["candidates"][0][1])

    def test_citations_count_posted_findings(self):
        new = kit.inline_body({"path": "a.py", "line": 1, "severity": "blocking", "body": "[R-01] 새 형식"})
        old = "**🔴 막음 / Blocking** · \\[R-02\\] 예전 형식"
        comments = [{"user": {"type": "Bot"}, "body": new}, {"user": {"type": "Bot"}, "body": old},
                    {"user": {"type": "User"}, "body": "[R-03] 사람이 쓴 글"}]
        original = learn.read_recent, kit.gh
        learn.read_recent, kit.gh = (lambda repo, days: [{"number": 7}]), (lambda endpoint, **kwargs: comments)
        try:
            self.assertEqual(learn.citations("me/app", 60), {"R-01": 1, "R-02": 1})
        finally:
            learn.read_recent, kit.gh = original

    def test_feedback_tells_replies_to_the_bot_from_replies_to_people(self):
        inline = [{"id": 1, "user": {"type": "Bot"}, "body": "AI 지적", "path": "a.py", "line": 1, "reactions": {"-1": 2}},
                  {"id": 2, "user": {"type": "User", "login": "kim"}, "body": "여긴 일부러 이렇게 했어요", "in_reply_to_id": 1},
                  {"id": 3, "user": {"type": "User", "login": "lee"}, "body": "트랜잭션으로 묶어 주세요", "path": "b.py"},
                  {"id": 4, "user": {"type": "User", "login": "kim"}, "body": "동의해요", "in_reply_to_id": 3}]

        def fake(endpoint, **kwargs):
            if endpoint.endswith("/reviews?per_page=100"):
                return [{"user": {"type": "User", "login": "lee"}, "body": "전체적으로 테스트가 없어요"}]
            if "/issues/" in endpoint:
                return [{"user": {"type": "Bot"}, "body": "bot"}, {"user": {"type": "User", "login": "kim"}, "body": "배포는 금요일 이후에"}]
            return inline
        original = learn.read_recent, kit.gh
        learn.read_recent, kit.gh = (lambda repo, days: [{"number": 7}]), fake
        try:
            found = learn.human_feedback("me/app", 14)
        finally:
            learn.read_recent, kit.gh = original
        self.assertEqual([item["kind"] for item in found],
                         ["thumbs_down", "reply_to_bot", "inline", "inline", "review", "conversation"])
        self.assertEqual([item["reply_to_bot"] for item in found], [False, True, False, False, False, False])

    def test_metrics_count_findings_fixed_before_merge_and_findings_people_disputed(self):
        now = datetime.now(timezone.utc).isoformat()
        prs = [{"number": 7, "updated_at": now, "merged_at": now}, {"number": 8, "updated_at": now, "merged_at": None}]

        def thread(severity, outdated, thumbs_down=0):
            body = kit.inline_body({"path": "a.py", "line": 1, "severity": severity, "body": "지적"})
            return {"isOutdated": outdated, "comments": {"nodes": [{"body": body, "reactionGroups": [
                {"content": "THUMBS_DOWN", "reactors": {"totalCount": thumbs_down}}]}]}}
        threads = [thread("blocking", True), thread("blocking", False, thumbs_down=1), thread("minor", True),
                   {"isOutdated": True, "comments": {"nodes": [{"body": "사람이 단 줄 코멘트", "reactionGroups": []}]}}]
        asked = []
        original = kit.gh, kit.graphql
        kit.gh = lambda endpoint, **kwargs: prs
        kit.graphql = lambda repo, number, selection: asked.append(number) or {"reviewThreads": {"nodes": threads}}
        try:
            counts = learn.finding_outcomes("me/app", 30)
        finally:
            kit.gh, kit.graphql = original
        self.assertEqual(asked, [7])                                   # an unmerged PR is not counted
        self.assertEqual(counts["blocking"], {"total": 2, "addressed": 1, "disputed": 1})
        self.assertEqual(counts["minor"], {"total": 1, "addressed": 1, "disputed": 0})
        self.assertEqual(counts["suggestion"]["total"], 0)            # a person's comment is not a finding

    def test_build_does_not_wipe_a_hand_written_file(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            make_repo(folder)
            (folder / "REVIEW.md").write_text("# Review\n\nAlways check totals.\n")
            self.assertNotEqual(self.build(folder).returncode, 0)   # no rules section
            (folder / "REVIEW.md").write_text("## Rules\n\n- **R-01** · `src/cart.py` · keep cents\n\n## Team notes\n\nask kim\n")
            self.assertNotEqual(self.build(folder).returncode, 0)   # a section would be lost
            self.assertIn("Team notes", (folder / "REVIEW.md").read_text())
            (folder / "REVIEW.md").write_text("## Rules\n\n- **R-01** · `src/cart.py` · keep cents\n")
            self.assertEqual(self.build(folder).returncode, 0)
            self.assertIn("**R-01**", (folder / "REVIEW.md").read_text())   # "## Rules" is the rules section

    def test_build_keeps_the_severity_and_do_not_report_sections(self):
        fresh = learn.review_text()
        for heading in (learn.SEVERITY, learn.SKIP, learn.RULES, learn.CHECKS):
            self.assertIn(heading, fresh)
        ours = ("## Severity rules\n\nA wrong total is blocking.\n\n## Do not report\n\n- src/gen/\n\n"
                "## Rules\n\n- **R-01** · `src/cart.py` · keep cents\n")
        self.assertEqual(learn.foreign_sections(ours), [])
        again = learn.review_text(learn.review_text(ours))
        for text in ("A wrong total is blocking.", "- src/gen/", "**R-01**"):
            self.assertEqual(again.count(text), 1)
        self.assertEqual([rule["id"] for rule in learn.parse_rules(again)], ["R-01"])

    def test_a_fix_of_a_recent_change_is_a_fix_forward(self):
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp)
            make_repo(repo)

            def commit(message, text, ago, name="cart.py"):
                (repo / "store" / name).write_text(text)
                stamp = (datetime.now(timezone.utc) - timedelta(days=ago)).isoformat()
                sh(repo, "git", "add", "-A")
                subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", message], check=True,
                               env={**os.environ, "GIT_COMMITTER_DATE": stamp, "GIT_AUTHOR_DATE": stamp})
            commit("feat: total", "total = 1\nold = 1\n", 100)
            commit("feat: discount", "total = 2\nold = 1\n", 20)
            commit("fix: discount total", "total = 3\nold = 1\n", 10)      # repairs a 10-day-old line
            commit("fix: old bug", "total = 3\nold = 2\n", 5)              # that line was 95 days old
            commit("feat: tune", "total = 4\nold = 2\n", 1)                # recent, but not a fix
            found = learn.read_fix_forwards(repo, 365)
            self.assertEqual([item["subject"] for item in found], ["fix: discount total"])
            self.assertEqual((found[0]["paths"], found[0]["repaired"][0]["subject"]),
                             (["store/cart.py"], "feat: discount"))

    def test_eval_scores_saved_reviews(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            case = json.loads((ROOT / "review-md" / "examples" / "eval-case.json").read_text(encoding="utf-8"))
            (folder / "bad.json").write_text(json.dumps(case), encoding="utf-8")
            clean = {"name": "clean", "pr": {"files": [changed("src/cart.py")]}, "expect": {"clean": True}}
            (folder / "clean.json").write_text(json.dumps(clean), encoding="utf-8")
            (folder / "bad.review.json").write_text(json.dumps(EXAMPLE), encoding="utf-8")
            (folder / "clean.review.json").write_text(json.dumps(clean_review()), encoding="utf-8")
            self.assertEqual([passed for _, passed, _ in learn.run_eval(folder, folder)], [True, True])
            (folder / "bad.review.json").write_text(json.dumps(clean_review()), encoding="utf-8")
            self.assertEqual([passed for _, passed, _ in learn.run_eval(folder, folder)], [False, True])

    def test_reverts_are_read_from_git(self):
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp)
            make_repo(repo)
            (repo / "src").mkdir()
            (repo / "src" / "batch.py").write_text("x = 1\n")
            sh(repo, "git", "add", "-A")
            sh(repo, "git", "commit", "-q", "-m", "Batch (#9)")
            sh(repo, "git", "revert", "--no-edit", "HEAD")
            reverts = learn.read_reverts(repo, 30)
            self.assertEqual([r["paths"] for r in reverts], [["src/batch.py"]])
            self.assertEqual(learn.revert_ratio(repo, 30), (1, 3))
        with tempfile.TemporaryDirectory() as temp:
            repo = Path(temp)
            make_repo(repo)
            sh(repo, "git", "checkout", "-q", "-b", "feature")
            (repo / "store" / "cart.py").write_text("x = 1\n")
            sh(repo, "git", "add", "-A")
            sh(repo, "git", "commit", "-q", "-m", "Add cart")
            sh(repo, "git", "checkout", "-q", "main")
            sh(repo, "git", "merge", "-q", "--no-ff", "feature", "-m", "Merge feature")
            sh(repo, "git", "revert", "-m", "1", "--no-edit", "HEAD")
            self.assertEqual(learn.read_reverts(repo, 30)[0]["paths"], ["store/cart.py"])


if __name__ == "__main__":
    os.chdir(ROOT)
    unittest.main()
