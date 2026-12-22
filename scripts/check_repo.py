"""Check that the repository is consistent. --sync copies the kit into each skill; --tests runs the tests.

The kit (kit/review.py, kit/learn.py) is written once at the repository root. Each skill gets a copy of
only the files it runs, so it still works when it is installed on its own.
"""
import argparse
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent
KIT_COPIES = {                                   # skill -> the kit files it runs or installs
    "pr-review": ("review.py",),
    "pr-review-setup": ("review.py", "learn.py"),
    "review-md": ("review.py", "learn.py"),      # learn.py imports review.py
}
KIT_FILES = ("review.py", "learn.py")
SKILLS = ("pr-review", "pr-review-setup", "review-md", "post-deploy-watch")
MAX_LINE = 600                                   # one line must not hide what the 100-line limit is for
SECTIONS = ("## 언제 쓰나", "## 순서", "## 근거", "## 하지 말 것")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sync", action="store_true")
    parser.add_argument("--tests", action="store_true")
    args = parser.parse_args()
    problems = []
    for skill, names in KIT_COPIES.items():
        for name in KIT_FILES:
            source, copy = ROOT / "kit" / name, ROOT / skill / "kit" / name
            if name not in names:
                if copy.exists():
                    problems.append(f"{skill}/kit/{name} is not used by that skill. Remove it.")
                continue
            if args.sync:
                copy.parent.mkdir(parents=True, exist_ok=True)
                copy.write_bytes(source.read_bytes())
            elif not copy.is_file() or copy.read_bytes() != source.read_bytes():
                problems.append(f"{skill}/kit/{name} differs from kit/{name}. Run scripts/check_repo.py --sync.")
    for skill in SKILLS:
        path = ROOT / skill / "SKILL.md"
        if not path.is_file():
            problems.append(f"{skill}/SKILL.md is missing.")
            continue
        text = path.read_text(encoding="utf-8")
        name = re.search(r"^name:\s*(\S+)\s*$", text, re.MULTILINE)
        if not text.startswith("---\n") or not name or name.group(1) != skill:
            problems.append(f"{skill}/SKILL.md: frontmatter name must be {skill}.")
        if len(text.splitlines()) > 100:
            problems.append(f"{skill}/SKILL.md is longer than 100 lines.")
        problems += [f"{skill}/SKILL.md:{number} is {len(line)} characters. Split it, or move detail to references/."
                     for number, line in enumerate(text.splitlines(), 1) if len(line) > MAX_LINE]
        problems += [f"{skill}/SKILL.md lacks the section {section!r}." for section in SECTIONS if section not in text]
        for link in re.findall(r"\]\(([^)#]+)\)", text):
            if "://" not in link and not (path.parent / link).exists():
                problems.append(f"{skill}/SKILL.md links to a missing file: {link}")
    for problem in problems:
        print("FAIL", problem)
    if args.tests:
        done = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", str(ROOT / "tests"), "-p", "test_*.py"])
        if done.returncode:
            problems.append("tests failed")
    print("OK" if not problems else f"{len(problems)} problem(s)")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
