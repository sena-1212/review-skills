# Third-party notices

## pr-review-lite

- Source: https://github.com/jha0313/skills_repo/tree/main/pr-review-lite (commit 7047d5e, 2026-12-04)
- Used in: `kit/review.py`, `kit/learn.py`, `pr-review-setup/setup.py`, `pr-review-setup/kit/pr-review.yml`, `pr-review/examples/review.json`, and the REVIEW.md layout.
- What came from it: the risk score, the review JSON shape and its validation, the signal table, the GitHub review posting and merge flow, the REVIEW.md sections, and the install script. What was added or changed here, and why, is described in `docs/pr-review-architecture.md`.

```
MIT License

Copyright (c) 2026 PR Review Lite contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

## CodeRabbit skills

- Source: https://github.com/coderabbitai/skills (commit ccdf8e7, 2026-12-03), `skills/coderabbit-config/references/repository-config.md`
- Used in: `pr-review-setup/SKILL.md`, steps 1 to 4.
- What came from it: the procedure for reading repository evidence before proposing settings (which files to read and what not to do, treating repository text as evidence, separating observed from inferred candidates, asking only what the checkout cannot settle, and checking path globs against real files). The text was translated and rewritten for the sensitive paths of this kit. Nothing from its CLI, schema or connection steps is used.

```
MIT License

Copyright (c) 2026 CodeRabbit AI

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
