# PR 리뷰 아키텍처 설계

[`pr-review-lite`][lite]와 영상 ["리뷰가 병목이다"][video]를 바탕으로 만든 `review-skills`의 설계와 근거다.

## 1. 목표와 전체 구조

| 목표 | 다루는 곳 |
|---|---|
| 사람의 개입을 줄인다. 스크립트가 위험 등급을 매기고 낮은 위험의 PR은 자동으로 머지한다 | 4장, 6장 |
| 리뷰 품질을 지킨다. 팀의 암묵지를 `REVIEW.md`에 쌓고, 사람은 의도·아키텍처·도메인 테스트만 본다 | 5장, 7장, 9장 |
| 배포 뒤에 지켜보고, 이상이 있으면 되돌리거나 수정 PR을 내고, 그 결과로 `REVIEW.md`를 갱신한다 | 8장, 9장 |
| `REVIEW.md`가 비대해지지 않게 줄인다 | 9장 |

```
[로컬]            [GitHub PR]                                     [머지 후]
자체 검증  ──►  ① 위험 등급(스크립트) ──► ② AI 리뷰 ───────► ③ 머지 게이트 ──► 배포 ──► ④ 모니터링
로컬 리뷰        risk:low/medium/high     REVIEW.md 읽음        자동 머지 또는          이상 시 롤백
(훅)                                      의도·설계·테스트·영향  사람에게 전달            또는 수정 PR
   ▲                                                                                       │
   └──────────── ⑤ REVIEW.md 갱신: 머지된 PR, revert, 장애, 리뷰 피드백 ◄──────────────────┘
```

스킬은 넷으로 나눈다. [영상][video]은 설치용과 리뷰용 둘로 나누고(12:54, 14:23), `pr-review-lite`에 없는 두 부분을 하나씩 더했다. 리뷰·학습·배포 후 확인·설치를 따로 두는 구성은 [gstack][gstack], [dyad][dyad], [getsentry/skills][getsentry], [wshobson/agents][wshobson]와 같다.

| 스킬 | 맡는 부분 | 바탕 |
|---|---|---|
| `pr-review-setup` | 민감 경로 후보 제안, 워크플로·게이트 스크립트·PR 템플릿·로컬 훅 설치 | `pr-review-lite`의 설치 부분, 3장, 6장 |
| `pr-review` | 로컬 브랜치나 PR 리뷰, 지적 반영과 재리뷰 | `pr-review-lite`의 리뷰 부분, 4·5·7장 |
| `review-md` | `REVIEW.md` 생성, 갱신, 응축, 평가 세트 | `pr-review-lite`의 REVIEW.md 생성 부분, 영상의 LEARN.py, 9장 |
| `post-deploy-watch` | 배포 후 관찰, 되돌리기, 장애 기록 | 8장, [gstack][gstack]의 `canary` |

공용 스크립트(`kit/`)는 스킬 폴더마다 그 스킬이 쓰는 파일만 사본으로 둔다. 문서에 나온 설치 단위가 스킬 폴더이고 폴더 밖 파일을 함께 설치한다는 안내는 없어서, 폴더 밖 파일에 기대지 않는다([Agent Skills 명세][agentskills]). [anthropics/skills][anthropics-skills](`docx`와 `pptx`의 `office/` 폴더)와 [coderabbitai/skills][cr-skills](스킬별 참조 문서)가 같은 방식이다.

## 2. 설계 원칙

| 원칙 | 내용 | 근거 |
|---|---|---|
| 판정은 코드, 판단은 모델 | 위험 점수, 라벨, 머지 여부는 스크립트가 정한다. 모델은 의도·설계·테스트·영향 평가와 지적만 낸다 | [skills_repo의 저장소 규칙][skills-repo-rules], [pr-agent][pr-agent](`deterministic_risk.py`), [open-code-review][ocr] |
| 위험은 변경이 정한다 | 등급은 작성자가 아니라 바뀐 경로와 규모로 정한다 | [Anthropic 글][anthropic-team], [Vercel 글][vercel] |
| AI 리뷰는 신호다 | 리뷰는 승인도 차단도 직접 하지 않는다(COMMENT로 게시). 게이트 코드가 리뷰 결과를 읽어 판정한다 | [`pr-review-lite`][lite], [Claude Code Review 문서][cc-review], [Codex 리뷰 문서][codex-gh] |
| 불확실하면 사람에게 | diff를 다 못 읽었거나, 모델 응답이 없거나, CI 상태를 모르면 자동 머지하지 않는다 | [`pr-review-lite`][lite](`github_review()`), [Vercel 글][vercel], [trailofbits/skills][trailofbits] |
| PR 내용은 신뢰하지 않는다 | 규칙과 스크립트는 기본 브랜치에서만 읽는다. PR의 코드를 체크아웃하거나 실행하지 않는다 | [`pr-review-lite`][lite](`read_rules()`, `github.workflow_sha` 체크아웃), [Claude Code Review 문서][cc-review] |

## 3. 로컬 단계

| 항목 | 설계 | 근거 |
|---|---|---|
| 자체 검증 | 에이전트가 테스트·빌드·린트를 직접 돌리고 실행 결과를 PR 본문에 남긴다 | [영상][video] 5:57, [Anthropic 글][anthropic-team], [Spotify 글][spotify] |
| 로컬 리뷰 | PR을 올리기 전에 `REVIEW.md` 기준으로 리뷰한다. GitHub 리뷰와 같은 점수와 🟢🟠🔴 표를 낸다 | [영상][video] 6:14, [`pr-review-lite` SKILL.md][lite-skill] 3단계 |
| 새 컨텍스트 | 로컬 리뷰는 코드를 만든 세션이 아니라 서브 에이전트나 다른 에이전트에서 돌린다 | [John Kim][john-kim] 12:20, [Matt Pocock][pocock] 12:30, [Anthropic 글][anthropic-team] |
| 훅 | PR을 만들 때 로컬 리뷰 결과가 없으면 막는다. 실제로 `gh pr create`를 실행하는 명령만 막고, 그 글자가 들어 있을 뿐인 명령은 통과시킨다. 훅은 세션의 현재 폴더에서 돌기 때문에 스크립트를 `${CLAUDE_PROJECT_DIR}` 기준으로 가리킨다. 스크립트가 없거나 예외로 죽으면 막지 않고 통과시킨다. 리뷰어가 리뷰 JSON 형식만 확인할 때는 `--check`를 붙여 로컬 리뷰 결과를 남기지 않는다 | [영상][video] 6:29, [Spotify 글][spotify](stop hook), [wshobson/agents][wshobson]. 훅 형식은 [Claude Code 훅 문서][cc-hooks] |
| PR 템플릿 | Summary, Test plan, Risk(되돌릴 수 있는가, 잘못되면 어디까지 영향이 가는가), How to revert, UI 변경이면 스크린샷 | [영상][video] 15:42, [Anthropic 글][anthropic-team], [Matt Pocock][pocock] 16:55 |
| PR 크기 | 사람에게 가는 PR이 200줄이나 파일 10개를 넘으면 리뷰가 나눠 달라고 요청한다. 기준은 `pr-review-lite`의 가산 조건과 같다 | [Laurie Voss][voss] 3:30, [Google의 Small CLs][google-small], [GitLab 리뷰 지침][gitlab-review] |

## 4. 위험 등급

[`pr-review-lite`][lite]의 `score()`를 쓴다. 모델을 쓰지 않는 계산이다. 점수(민감 경로 +72, 동작 변경 +32, 문서·테스트 +8, 200줄 초과 +12, 파일 10개 초과 +10, diff를 다 못 읽음 +24)와 등급 경계는 `pr-review-lite`와 같다.

| 등급 | 점수 | 대표 변경 |
|---|---|---|
| LOW 🟢 | 0–24 | 문서, 테스트, 스타일처럼 표시·문서·테스트 범위만 바꾼 변경 |
| MEDIUM 🟠 | 25–69 | 일반 동작 코드와 설정 변경 |
| HIGH 🔴 | 70–100 | 결제, 인증·권한, 보안, 마이그레이션, 시크릿 경로와 CI·배포·인프라 파일의 변경 |

`pr-review-lite`에 더하거나 바꾼 것:

| 항목 | 설계 | 근거 |
|---|---|---|
| 기본 민감 경로 | `pr-review-lite`의 단어(결제, 인증, 권한, 마이그레이션, 배포, 시크릿, 워크플로)에 인증(`authentication`, `oauth`), 보안(`security`, `crypto`), 인프라(`infra`, `terraform`, Dockerfile, docker-compose, `*.tf`, `*.hcl`), 배포(`deployment`, `release`, GitHub 밖의 CI 설정 파일)를 더했다 | 파일 목록은 [pr-agent][pr-agent]의 기본 민감 경로에서 가져왔다. 인증, 보안, 인프라는 [Vercel][vercel]이 HIGH로, 릴리스는 [Anthropic 글][anthropic-team]이 항상 사람이 보는 변경으로 든다 |
| 저장소 지정 경로 | `sensitive_paths`에 적은 경로는 HIGH다. 민감 도메인과 함께, 잘못되면 앱 전체에 영향이 가는 공용 코드(진입점, 공용 인프라, 공유 상태)를 적는다 | [영상][video] 7:06, [Vercel 글][vercel], [Anthropic 글][anthropic-team], [John Kim][john-kim] 3:50 |
| 설치할 때 후보 제안 | 기본값은 경로 이름만 보므로 이름이 다른 인증·결제 코드는 못 잡는다. 그래서 `pr-review-setup`이 CODEOWNERS, 기여 문서, 폴더 구조, CI 설정, 대표 소스를 읽어 후보를 근거와 함께 제안한다. 코드로 확인한 후보와 추정한 후보를 구분하고, 추정은 사용자가 확인한 것만 넣는다. 설치 스크립트는 기본값과 고른 glob이 실제 파일 몇 개에 맞는지 보여 준다 | [CodeRabbit의 설정 스킬][cr-config](MIT)에서 저장소 근거를 읽는 절차를 가져와 고쳤다: 근거 파일을 골라 읽고, 관찰과 추정을 나누고, 저장소가 정해 주지 못하는 것만 묻고, glob을 실제 파일에 대조한다(근거 한 곳). 이름이 아니라 하는 일로도 찾는다: 돈(가격, 쿠폰, 포인트, 주문 금액), 개인정보, 로그인·결제 같은 핵심 흐름. 장애 등급에서 가장 무겁게 치는 피해가 이것들이다([Atlassian][atlassian-sev], [PagerDuty][pagerduty-sev]). CodeRabbit도 저장소별 위험 기준의 예로 청구 변경을 든다([설정 문서][cr-configuration]) |
| CODEOWNERS | 스크립트가 읽지 않는다. 설치할 때 경로를 골라 `sensitive_paths`에 적는다 | [CodeRabbit][cr-risk], [Claude Approvals][approvals], [pr-agent][pr-agent], [Cursor][cursor-approval]는 CODEOWNERS를 읽지 않고 설정 파일에 경로를 적는다. 직접 읽어 위험 판정에 쓰는 곳은 [Vercel][vercel] 한 곳이다 |
| 장애·revert 경로 | 장애나 revert가 있었던 경로는 30일 동안 HIGH다. 테스트·문서 경로여도 같다. 30일은 정한 값이다: 에이전트로 자주 머지하고 배포하는 저장소에서는 코드가 빨리 바뀐다. 저장소마다 `incident_days`로 바꾼다 | [영상][video] 7:06, [Meta DRS 논문][meta-drs]. [Google][google-bugpred]은 시간 감쇠, [Meta][meta-pts]는 7~56일의 기간 창(장애가 아니라 테스트 실패율)을 두고 무기한 사례는 없다 |
| 리뷰와 에이전트를 좌우하는 파일 | `REVIEW.md`(하위 폴더 포함), `CLAUDE.md`, `AGENTS.md`, `.github/pr-review/`, 워크플로, 에이전트 설정·훅·스킬(`.claude/`, `.agents/`, `.codex/`, `.mcp.json`. `npx skills add`는 스킬을 `.agents/skills/`에 두고 `.claude/skills/`에서 링크한다), Git 훅(`.husky/`, `.githooks/`)을 바꾸는 PR은 HIGH다. `.claude/skills/`의 `SKILL.md`도 문서로 보지 않는다 | [pr-agent][pr-agent](`.pr_agent.toml`이 민감 경로), [Anthropic 글][anthropic-team], [Cursor][cursor-approval](정책 파일 변경은 사람 리뷰), [claude-code-action 보안 문서][cca-security](PR에서 `.claude/`, `.mcp.json`, `.husky/`를 기본 브랜치 것으로 되돌린다) |
| 테스트·문서 판정 | 폴더 이름(`tests`, `docs` 등)이나 테스트 파일 이름 패턴일 때만 테스트·문서로 본다. `.github/workflows/` 아래는 예외로 치지 않는다 | `pr-review-lite`는 경로 어디든 `test`, `docs` 단어가 있으면 예외로 쳐서 `0003_add_test_table.sql`, `workflows/test.yml`이 LOW가 된다. [pr-agent][pr-agent]의 민감 경로에는 테스트 예외가 없다 |
| 제외 파일의 가산 | 5장의 제외 파일은 patch가 없어도 +24를 더하지 않는다 | 제외 파일을 모델 리뷰에서 뺀 데 따른 것이다. 문서와 이미지를 함께 바꾼 PR이 MEDIUM이 되는 것을 막는다 |

## 5. AI 리뷰

[`pr-review-lite`][lite]의 모델 호출과 리뷰 JSON 형식을 쓴다.

### 모델에 주는 것

| 항목 | 설계 | 근거 |
|---|---|---|
| 기본 입력 | PR 제목·본문, diff, 기본 브랜치의 `REVIEW.md`(20KB까지. 넘으면 줄 단위로 자르고 리뷰 본문에 경고를 적는다) | [`pr-review-lite`][lite](`MAX_RULES_BYTES`) |
| 다른 지침 파일 | base 커밋의 `CLAUDE.md`, `AGENTS.md`, 하위 폴더 `REVIEW.md`를 루트와 바뀐 파일의 상위 폴더에서 읽는다. 합쳐서 20KB까지 | [Claude Code Review][cc-review](CLAUDE.md), [pr-agent][pr-agent](AGENTS.md), [CodeRabbit][coderabbit] |
| 입력 한도 | 모델에 주는 입력이 100KB(`max_model_kb`)를 넘으면 잘라서 넣지 않고 모델 리뷰를 하지 않는다. 그 PR은 리뷰 미완료라서 사람에게 간다. 일부만 본 리뷰가 자동 머지로 이어지지 않게 하려는 것이다 | [`pr-review-lite`][lite](`MAX_MODEL_BYTES`) |
| 출력 한도와 제한 시간 | 모델 응답 상한은 16000토큰(`max_output_tokens`), 호출 한 번의 제한 시간은 180초(`model_timeout_sec`)이고 저장소마다 바꿀 수 있다. 응답이 잘리거나 시간이 넘으면 리뷰 미완료다. 리뷰와 막는 지적 확인이 각각 한 번씩 다시 부를 수 있어 호출은 많으면 네 번, 기본값으로 12분이다. 워크플로 제한 시간은 15분이고, CI를 20분까지 기다리는 자동 머지 설치는 30분이다 | [Anthropic 문서][adaptive-thinking](`max_tokens`는 사고와 응답을 합친 상한이다). 16000은 [Anthropic 모델 이전 가이드][model-migration]의 예시 값이다(2026-12-22 확인). 사고를 끌 수 없는 모델이 있어 여유를 둔다 |
| 제외 파일 | lock 파일, 생성 코드, 빌드 산출물, 바이너리와 `skip_paths`의 경로는 모델에 주지 않고 리뷰 본문에 적는다. 제외 파일이 있어도 자동 머지는 허용한다. 바뀐 파일이 전부 제외되면 사람에게 넘긴다 | [CodeRabbit][coderabbit]은 제외하고도 승인한다. [pr-agent][pr-agent]는 제외 파일이 있으면 자동 승인하지 않는다 |
| 연결된 이슈 | PR이 닫는 이슈를 3개까지 읽어 충족 / 미충족 / 불분명을 리뷰에 적는다. 판정에는 쓰지 않는다 | [CodeRabbit][coderabbit](Issue Assessment 기본이 경고), [pr-agent][pr-agent] |
| 건너뛰는 PR | 봇 계정의 PR(`skip_bots`, 기본 켬), 지정한 라벨이나 제목 키워드의 PR은 리뷰도 자동 머지도 하지 않는다 | [pr-agent][pr-agent](봇 PR을 기본으로 건너뜀), [CodeRabbit][cr-auto] |
| 리뷰 모델 | OpenAI와 Anthropic을 둘 다 지원한다(`pr-review-lite`는 OpenAI만). 모델 이름은 제공사별로 받고, 이름이 없는 Anthropic은 고르지 않는다. `auto`는 PR 제목·본문·브랜치 이름에 흔적이 남은 작성 도구와 다른 쪽을 고른다 | [영상][video](Claude Code로 쓰고 Codex로 리뷰), [`codex-review` 스킬][codex-review], [판교 뚜벅초 영상][pangyo]. 자동 선택은 [Greptile 발표][greptile-talk]뿐이다(근거 한 곳) |
| Anthropic 호출 | 구조화 출력(`output_config.format`)을 쓴다. 강제 도구 호출은 현재 모델에서 400 오류다. 응답이 스키마에 맞지 않아 중단되면(`schema_enforcement_failed`) 버리고 한 번만 다시 부른다. 그래도 안 되면 리뷰 미완료다 | [Anthropic 구조화 출력 문서][structured], [모델 이전 가이드][model-migration] |

### 평가와 지적

| 항목 | 설계 | 근거 |
|---|---|---|
| 평가 순서 | 의도 → 아키텍처 → 테스트 → 영향 → 인라인 지적. 각각 🟢🟠🔴와 한 줄 이유. 한 줄 이유가 길면 끝을 잘라 쓴다 | [영상][video] 1:54–5:28, [`pr-review-lite`][lite](`REVIEW_SCHEMA`) |
| 고객 영향 | 바뀐 동작이 고객의 돈, 데이터, 보안, 또는 전체·대다수 사용자의 핵심 흐름에 피해를 줄 수 있으면 🔴로 사람에게 보낸다. 일부 사용자만이거나 범위를 판단할 수 없으면 🟠다. 위험 점수와 등급은 바꾸지 않는다 | [CodeRabbit Merge Risk][cr-merge-risk](데이터 무결성·보안·가용성·권한), [Qodo Merge Risk][qodo-risk](손상 정도), [Warp][warp-risk](impact), [Atlassian][atlassian-sev]·[PagerDuty][pagerduty-sev](범위로 장애 등급을 나눔) |
| 지적 등급 | blocking / suggestion / minor. 더해진 줄에 단다. 막는 지적은 diff에 함께 나오는 바뀌지 않은 줄에도 단다. 코드를 지워서 생긴 버그는 가리킬 더해진 줄이 없기 때문이다. 고칠 것이 없으면 없다고 쓴다 | [`pr-review-lite`][lite](`validate_review()`), [`codex-review` 스킬][codex-review]. 바뀌지 않은 줄에도 달 수 있다는 것은 [GitHub 문서][gh-review-comments](`side`) |
| 지적 개수 | 모델에는 찾은 것을 모두 적게 하고, 막는 지적을 확인한 뒤 코드가 줄인다. 막는 지적은 같은 줄에 여럿이어도 하나씩 확인하고 개수 제한 없이 모두 보이고, 나머지는 심각한 순으로 5개만 남기고 생략한 개수를 적는다. 막는 지적을 숨기면 고쳐지지 않은 채 다음 리뷰를 통과할 수 있다. 지적, 의도, 아키텍처 글이 1200자를 넘으면 리뷰를 버리지 않고 끝을 자른다. `pr-review-lite`는 찾을 때부터 5개로 제한한다 | 최신 모델은 "심각한 것만" 같은 지시를 그대로 따라 덜 보고하므로, 모두 보고하게 하고 따로 거르라고 한다([Anthropic 프롬프트 문서][prompting-opus], [CodeRabbit 평가][cr-opus5]). 상한은 사소한 지적에만 두고([Claude Code Review 문서][cc-review-customize]), 게시하지 않은 개수를 적는다([재리뷰 문서][cc-review-prs]) |
| 심각도와 제외 | `REVIEW.md`에 심각도와 "보고하지 않을 것" 칸이 있으면 등급과 지적 여부를 그 기준으로 정한다. 보안 문제와 데이터 손실은 이 칸으로 낮추거나 숨기지 못한다 | [Claude Code Review 문서][cc-review-customize](예시의 What Important means here, Do not report), [Claude Code 글][cc-best](실패의 정의, 건너뛸 것) |
| 규칙 인용 | 규칙을 적용한 지적은 `[R-01]`로 시작한다. 인라인 댓글에는 규칙 ID를 숨은 주석으로도 넣고 인용 집계는 그 주석을 읽는다 | `[R-01]`은 [`pr-review-lite`][lite]. 숨은 주석은 [CodeRabbit][coderabbit], [open-code-review][ocr], [pr-agent][pr-agent]가 모두 쓴다 |
| 지적 확인 | 로컬 리뷰는 지적마다 `파일:줄`을 열어 확인하고 틀린 지적은 지운다. GitHub 리뷰는 막는 지적만 그 파일 전체와 함께 모델에 한 번 더 묻고, 코드와 맞지 않으면 고치면 좋음으로 낮추고 이유를 지적에 붙인다. 글이 길면 지적을 줄이고 이유는 자르지 않는다. 판단이 서지 않거나 호출이 실패하면 그대로 둔다(`verify_blocking`) | [Claude Code Review 문서][cc-review](Verify 단계), [Claude Code Review 영상][cc-review-video](찾는 에이전트와 검증 에이전트), [Cursor Bugbot 글][cursor-building](검증 모델로 오탐 거름), [Uber uReview][uber], [`codex-review` 스킬][codex-review] |
| 테스트의 질 | 테스트가 있다는 것만으로 🟢를 주지 않는다. 구현을 그대로 다시 단언하는 테스트, 실패할 수 없는 테스트, 꺼 버린 테스트를 지적한다 | [Matt Pocock][pocock] 5:00, [John Kim][john-kim] 7:00, [Spotify 글][spotify] |
| 되돌릴 수 없는 변경 | 데이터 삭제, 사용자에게 나가는 메일·결제처럼 되돌릴 수 없는 부작용이 있으면 🔴로 사람에게 보낸다. 스키마·데이터 포맷 변경은 두 단계(새 형식을 읽게만 함 → 새 형식으로 씀)로 나뉘었는지 보고, 한 PR에서 같이 하면 🔴다 | [Matt Pocock][pocock] 17:00, [John Kim][john-kim] 10:10, [AWS Builders' Library][aws-rollback], [Google CRE 글][google-cre] |
| 변경 요약 | 리뷰 댓글에 접힌 Walkthrough를 넣는다: 요약 문단, `Layer / File(s)`와 `Summary` 표, 호출 흐름이 바뀐 PR에만 Mermaid `sequenceDiagram`. 판정에는 쓰지 않는다 | [CodeRabbit][cr-walk], [Greptile][greptile-docs], [pr-agent][pr-agent]가 기본 기능으로 둔다. 형식은 CodeRabbit이 쓰인 실제 PR 두 건([TanStack/cli#490][tanstack-pr], [akash-network/console#3544][akash-pr]) |

### 수정과 재리뷰

| 항목 | 설계 | 근거 |
|---|---|---|
| 지적 처리 | blocking과 suggestion은 작성 에이전트가 수정 커밋으로 반영하고 다시 올린다. 판단이 필요한 것만 사람에게 질문으로 남긴다 | [Matt Pocock][pocock] 15:20, [John Kim][john-kim] 14:40, [영상][video] 9:40, [Anthropic 글][anthropic-team] |
| 라운드 상한 | 리뷰와 수정은 3라운드까지(`max_rounds`). 넘으면 사람에게 넘긴다 | [Anthropic 글][anthropic-team](50라운드 사례 뒤 3라운드), [`codex-review` 스킬][codex-review], [Stripe 글][stripe] |
| 재리뷰 범위 | GitHub 쪽은 2라운드부터 모델에 PR 전체 diff, 직전 리뷰 뒤에 바뀐 부분, 이미 단 지적을 함께 준다(로컬 재리뷰는 바뀐 diff만 준다). 판정은 PR 전체로 하고, 같은 파일·줄에 이미 단 지적은 다시 달지 않는다. 막는 지적은 같은 내용이 열린 스레드로 남아 있을 때만 생략한다. 내용이 다르거나 예전 스레드가 resolve됐으면 새로 단다. 달지 않으면 왜 🔴인지 볼 곳이 없다. 막는 문제는 PR 어디에 있든 보고하게 하고, 나머지 새 지적만 바뀐 줄로 줄인다. 이전의 막는 지적은 줄에 달지 못한 것까지 모두 모델에 준다 | 바뀐 diff만 주면 자동 머지가 일부만 본 리뷰에 기댄다. [pr-agent][pr-agent]는 증분 리뷰로는 자동 승인하지 않는다. [CodeRabbit][cr-auto]과 [open-code-review][ocr]도 증분 리뷰를 한다 |
| 열린 막는 지적 | 이 워크플로가 단 막는 지적의 스레드가 resolve되지 않았고 그 줄도 바뀌지 않았으면, 모델이 다시 지적하지 않아도 코드가 자동 머지를 막는다. 스레드를 읽지 못해도 막는다. 줄이 바뀌었으면 고쳐졌는지는 재리뷰가 판단한다. 다른 줄을 고쳤거나 틀린 지적이면 스레드를 resolve한다. resolve는 워크플로를 시작하지 않으므로([GitHub 문서][gh-events]) 다시 실행해야 하고, 그 커밋의 판정이 이미 🔴면 새 커밋이 필요하다. 줄에 달지 못한 막는 지적은 resolve할 스레드가 없으므로, 이전 리뷰에 하나라도 있었으면 그 PR은 사람이 확인하고 머지한다 | [Anthropic 글][anthropic-team](버그·보안 리뷰의 지적이 열려 있으면 머지 불가, 이유를 적고 닫음), [Cursor Bugbot 문서][bugbot-docs](이전 리뷰의 미해결 코멘트가 없어야 통과) |
| 같은 커밋의 재실행 | 이미 리뷰를 게시한 커밋으로 워크플로가 다시 돌면 모델을 부르지 않고 게시된 판정(리뷰 본문의 숨은 표식)을 쓴다. 판정을 바꾸려면 새 커밋이 필요하다 | `pr-review-lite`는 머지 단계에서 모델을 다시 불러, 🔴였던 리뷰가 재실행으로 뒤집힐 수 있다. [pr-agent][pr-agent]도 바뀐 것이 없으면 다시 리뷰하지 않는다 |
| 고쳐진 지적의 스레드 | 워크플로가 단 스레드 가운데 GitHub이 outdated로 표시했고 사람 답글이 없는 것을 닫는다. `contents: write`가 필요해 자동 머지를 켠 설치에서만 동작한다 | [open-code-review][ocr](outdated 기준). [CodeRabbit][coderabbit]과 [Claude Code Review][cc-review]는 모델이 판단한다 |

## 6. 머지 게이트

게이트는 스크립트다. 아래를 모두 만족하면 자동 머지하고, 하나라도 어긋나면 사람에게 넘긴다.

| 조건 | 근거 |
|---|---|
| 현재 head 커밋의 CI가 통과했다. 성공한 체크가 하나도 없으면 통과로 보지 않는다. PR에서 도는 워크플로가 없는 저장소에 자동 머지를 켜면 설치할 때 경고한다 | [`pr-review-lite`][lite](`ci_status()`) |
| 전체 판정(위험·의도·아키텍처·테스트·영향·되돌림·인라인 가운데 가장 높은 신호)이 🔴가 아니다 | [`pr-review-lite`][lite](`review_summary()`) |
| 리뷰한 커밋과 지금 head가 같다 | [`pr-review-lite`][lite], [Anthropic 글][anthropic-team], [pr-agent][pr-agent](푸시 시 승인 철회) |
| 모델 리뷰가 끝났다. 응답 실패, 입력 한도 초과, 리뷰 없음은 미완료다(`pr-review-lite`는 API 키가 없으면 모델 리뷰 없이도 머지한다) | [영상][video] 8:30, [Anthropic 글][anthropic-team], [pr-agent][pr-agent](전체를 리뷰하지 못하면 자동 승인 안 함) |
| 위험 등급이 `auto_merge`로 허용한 등급 이하다 | 아래 표 |
| 이전 리뷰의 막는 지적 가운데 열린 스레드가 없고, 줄에 달지 못한 것도 없었다 | 5장 |
| 리뷰가 3라운드를 넘지 않았다 | 5장 |
| 저장소 변수 `PR_REVIEW_AUTO_MERGE`가 `off`가 아니다 | [Vercel 글][vercel](revert 비율이 기준선의 3배면 중단), [Meta RADAR 논문][meta-radar](일시 중지 스위치) |

| 등급 | 처리 | 근거 |
|---|---|---|
| LOW 🟢 | 자동 머지 | [영상][video] 7:47, [Anthropic 글][anthropic-team], [Vercel 글][vercel], [Meta RADAR 논문][meta-radar] |
| MEDIUM 🟠 | 자동 머지 | [`pr-review-lite`][lite]와 [영상][video]은 자동 머지, [Anthropic 글][anthropic-team]은 사람 1명 |
| HIGH 🔴 | 항상 사람 | [`pr-review-lite`][lite], [영상][video] 16:57, [Vercel 글][vercel], [Anthropic 글][anthropic-team] |

- **허용 등급은 설정값이다.** `auto_merge`는 `off` / `low` / `medium`이고 설치 기본값은 `off`다. 설치할 때 사용자에게 묻고, 묻지 않고 정하지 않는다([`pr-review-lite` SKILL.md][lite-skill]).
- **끄는 스위치는 사람이 쓴다.** `learn.py metrics`가 revert 비율을 보이고 기준선의 3배(`--factor`)를 넘으면 알리지만 자동으로 끄지는 않는다.
- **작성자 조건은 없다.** `pr-review-lite`에 없어서 넣지 않았다. 공개 저장소에서 자동 머지를 켜면 외부 기여자의 PR도 조건을 만족하면 사람 없이 머지된다.
- **`pr-review-lite`가 밝힌 제약.** `GITHUB_TOKEN`으로 머지한 커밋은 `push` 워크플로를 시작하지 않는다. 브랜치 보호가 승인 리뷰를 요구하면 자동 머지가 막힌다.
- **CI 대기.** 머지 단계는 CI를 20분까지만 기다리고, 그 뒤에 다시 깨우는 트리거는 없다.

## 7. 사람이 보는 것

자동 머지되지 않은 PR만 사람에게 온다. 인라인 지적은 에이전트끼리 고치고, 사람에게는 아래 묶음을 보인다.

| 보이는 것 | 사람이 판단하는 것 | 근거 |
|---|---|---|
| 의도 요약과 신호 | 이 변경이 필요한가. 에이전트가 의도를 맞게 이해했는가 | [영상][video] 8:56, 17:50, [Anthropic 글][anthropic-team] |
| 영향받는 아키텍처와 신호 | 기존 설계를 위반하지 않는가. 덧대기 식 수정이 아닌가 | [영상][video] 3:50, [GitLab 리뷰 지침][gitlab-review], [Cloudflare 글][cloudflare-review] |
| Test plan과 실행 결과 | 도메인 지식이 있어야 떠올릴 테스트가 빠지지 않았는가 | [영상][video] 4:55, 16:32, [Lauren Tan][lauren-tan] |
| 걸린 `REVIEW.md` 규칙 ID | 과거 장애와 같은 실수가 아닌가 | [영상][video] 11:29, [`pr-review-lite`][lite] |
| 영향과 되돌림 신호 | 되돌릴 수 없거나 고객 영향이 크면 꼼꼼히, 되돌릴 수 있고 영향이 좁으면 가볍게 본다 | [Matt Pocock][pocock] 16:55, [John Kim][john-kim] 10:10, [Anthropic 글][anthropic-team] |

## 8. 배포 후 단계

`pr-review-lite`에는 이 단계의 구현이 없고 [영상][video]에 설명만 있다. 전부 더한 부분이다.

| 항목 | 설계 | 근거 |
|---|---|---|
| 배포 환경 | 특정 환경에 묶지 않는다. 헬스 체크 주소와 명령, 임계값, 되돌리는 명령을 설정(`watch.json`)으로 받는다 | 대상 애플리케이션마다 다르다 |
| 관찰 기준 | 배포 직후 정해진 시간 동안 설정에 적은 절대 임계값으로 본다 | [Flagger][flagger]와 [Argo Rollouts][argo]가 절대 임계값을 쓴다. "배포 전 기준값의 2배"를 임계값으로 쓰는 방식은 공식 사례를 찾지 못했다 |
| 경보 | 같은 이상이 3번 연속 확인될 때만 경보다(`confirm`) | [Kubernetes probe][k8s-probe] 기본값 3, [Argo Rollouts][argo](`failureLimit`), [gstack][gstack] `canary`(두 번 연속) |
| 판정 규칙 | 주소가 응답하지 않으면 이상으로 센다. 신호를 못 읽은 회차는 연속 횟수를 끊지 않는다. 모든 체크의 마지막 측정이 정상일 때만 이상 없음이다 | [gstack][gstack] `canary`(페이지 로드 실패는 치명), [Kubernetes probe][k8s-probe] |
| 원래 나쁘던 체크 | 배포 전부터 나쁘던 체크는 보고만 하고 경보에서 뺀다 | [gstack][gstack] `canary`(근거 한 곳) |
| 되돌리기 | 경보가 나면 자동으로 되돌린다(`rollback_mode: auto`. `approve`면 사람 승인). 원인 분석은 되돌린 뒤에 한다 | [Google CRE 글][google-cre], [AWS Builders' Library][aws-handsoff], [Cloudflare 글][cloudflare-deploy] |
| 자동 롤백의 전제 | 스키마·데이터 포맷 변경이 두 단계로 나뉘어 머지돼야 되돌려도 안전하다. 5장의 리뷰가 이것을 확인한다. 마이그레이션 경로는 HIGH라서 사람도 본다 | [AWS Builders' Library][aws-rollback](Prepare / Activate), [Google CRE 글][google-cre]. 마이그레이션 배포를 자동 롤백에서 빼는 사례는 [GitLab][gitlab-postdeploy] 한 곳뿐이라 따르지 않았다 |
| 판정이 불확실할 때 | 조치하지 않고 사람에게 알린다 | [Argo Rollouts][argo](Inconclusive), [Flagger][flagger] |
| 수정 PR | 수정은 PR로 만들고 3~6장의 같은 절차를 거친다 | [Azure 안전 배포 지침][azure-safe], [Datadog][datadog]·[Sentry][sentry]·[incident.io][incidentio], [Anthropic SDLC 글][anthropic-sdlc] |
| 기록 | 롤백과 장애를 한 줄씩 기록한다(어느 PR, 어느 경로, 어떤 증상, 어느 단계가 잡았어야 했나). 9장의 입력이다 | [Anthropic 글][anthropic-team], [Google SRE의 포스트모템 글][google-postmortem] |

## 9. REVIEW.md 갱신과 응축

**형식.** `REVIEW.md`에는 심각도, 보고하지 않을 것, 규칙, 검사 네 섹션만 둔다. 모두 리뷰 방식을 바꾸는 지시다. 장애와 revert는 `.github/pr-review/history.md`에 두고, 없으면 파일을 만들지 않는다. 리뷰 모델은 `REVIEW.md`만 읽고, 위험 점수 계산이 `history.md`의 위험 경로를 읽는다. 머지된 PR의 목록은 읽는 곳이 없으므로 남기지 않는다. PR에서 배우는 일은 `learn.py feedback`과 `outcomes`가 필요할 때 이력을 직접 읽어서 한다([Claude Code 팀 글][cc-best]도 `gh`로 최근 PR을 훑으라고 한다). `pr-review-lite`와 영상은 규칙, 검사, 위험 경로, 있었던 일을 모두 `REVIEW.md`에 두지만, 스타 500 이상 저장소 10곳의 `REVIEW.md`([anthropics/anthropic-sdk-python][ex-anthropic], [vercel/next.js][ex-next], [oven-sh/bun][ex-bun] 등)와 [Claude Code Review 문서][cc-review-customize]는 이력을 두지 않는다.

| 파일 | 섹션 | 내용 | 채우는 주체 |
|---|---|---|---|
| `REVIEW.md` | 심각도, 보고하지 않을 것 | 이 저장소에서 무엇이 실패인지, CI가 막는 것처럼 지적하지 않을 것(5장) | 스킬이 후보를 만들고 사람이 PR로 승인 |
| `REVIEW.md` | 규칙 | `- **R-01** · 경로 · 지킬 것 · 확인 방법 · 근거`. 코드를 봐도 알 수 없는 것만 적는다 | 스킬이 후보를 만들고 사람이 PR로 승인 |
| `REVIEW.md` | 검사 | 실제로 돌릴 검사 명령 | 스킬이 CI 설정에서 찾음 |
| `history.md` | 위험 경로, 있었던 일 | 최근 장애·revert가 났던 경로와 그 사건 표. 기록이 있을 때만 있다 | 스크립트가 실행마다 다시 만듦 |

| 갱신 입력 | 근거 |
|---|---|
| 머지된 PR과 열린 PR | [영상][video] 11:00, [`pr-review-lite`][lite] |
| revert 커밋과 8장의 장애 기록 | [영상][video] 11:58, [Anthropic 글][anthropic-team], [Greptile 발표][greptile-talk] |
| 처음 만들 때는 지난 1년치를 읽는다 | [실밸개발자 영상][context-short](PR을 전부 읽음), [Anthropic PR 글][anthropic-prs](12개월), [Cursor Bugbot 문서][bugbot-docs](이력을 한꺼번에 읽혀 규칙 생성) |
| 뒤따른 수정(fix-forward) | revert 없이 고친 문제도 평가 사례 후보다. `learn.py outcomes`가 제목과 `git blame`(30일 안에 쓴 줄을 고쳤는지)으로 후보를 뽑고 사람이 확인한다. 결과 신호로 쓰는 것은 [Anthropic PR 글][anthropic-prs]에서 가져왔다(근거 한 곳). 30일은 정한 값이다 |
| 사람이 달았는데 AI가 놓친 코멘트, 사람이 틀렸다고 한 AI 지적 | [Cursor Bugbot 글][cursor-bugbot], [ByteDance BitsAI-CR 논문][bytedance], [Google AutoCommenter 논문][autocommenter], [Matt Pocock][pocock] 20:00 |

| 갱신·응축 규칙 | 근거 |
|---|---|
| 변경은 PR로 올리고 사람이 승인한다. 리뷰는 기본 브랜치의 파일만 읽으므로 머지된 뒤에 적용된다 | [`pr-review-lite`][lite], [Claude Code Review 문서][cc-review], [GitLab 리뷰 지침][gitlab-review] |
| 규칙마다 근거를 단다(PR 번호, 장애 기록, 파일·명령) | [`pr-review-lite` SKILL.md][lite-skill] 2단계, [영상][video] 15:26 |
| 루트 `REVIEW.md`는 20KB 안으로 유지한다. 8KB를 넘으면 응축을 검토한다 | [`pr-review-lite`][lite](`MAX_RULES_BYTES`), [Anthropic 글][anthropic-team], [Codex AGENTS.md 문서][codex-agents](지침 합계 32KiB). 조사한 실제 `REVIEW.md` 10개 가운데 8개가 8KB 아래다 |
| 린트·포맷·타입처럼 CI가 강제하는 것은 적지 않는다. 같은 지적이 반복되면 CI 검사로 옮기고 규칙에서 지운다 | [Claude Code Review 문서][cc-review], [Codex 리뷰 문서][codex-gh], [Google Tricorder][tricorder] |
| 일정 기간 인용되지 않은 규칙, 가리키는 경로가 사라진 규칙, 서로 겹치는 규칙을 삭제 후보로 뽑아 PR로 올린다 | [Cursor Bugbot 글][cursor-bugbot](비활성화), [ByteDance BitsAI-CR 논문][bytedance](지표로 규칙 제거), [Google Tricorder][tricorder] |
| 상한에 가까워지면 영역별 하위 `REVIEW.md`로 나눈다. 리뷰는 바뀐 파일의 상위 폴더에 있는 것을 읽는다(5장) | [Claude Code Review 문서][cc-review-customize](하위 디렉터리 REVIEW.md), [Codex AGENTS.md 문서][codex-agents](중첩 AGENTS.md), [GitHub Copilot 문서][copilot-custom] |
| 리뷰 규칙은 `REVIEW.md`에만 둔다. 구현 에이전트가 읽는 `CLAUDE.md`·`AGENTS.md`에 넣지 않는다 | [Matt Pocock][pocock] 11:10, [Claude Code Review 문서][cc-review] |

**평가 세트.** revert, 장애, 뒤따른 수정을 부른 PR과 문제없는 PR 몇 건을 사례로 모아 두고, `REVIEW.md`·프롬프트·모델을 바꿀 때 리뷰를 다시 돌려 예전 버그를 여전히 잡는지, 헛지적이 늘지 않는지 본다. 채점은 blocking 여부만 본다. 근거: [Anthropic 글][anthropic-team](incident를 평가 세트로), [Greptile 발표][greptile-talk] 7:40, [Uber uReview][uber], [Laurie Voss][voss] 20:20.

**지적 처리 비율.** `learn.py metrics --repo`가 머지된 PR의 리뷰 지적 가운데 그 줄의 코드가 바뀐 비율과 👎 수를 등급별로 센다. 평가 세트는 "버그를 잡는가"를, 이 비율은 "지적이 쓸모 있는가"를 본다. 줄이 다른 이유로 바뀐 경우도 세므로 조금 높게 나온다. 근거: [Claude Code Review 영상][cc-review-video](지적마다 고침·틀림·상관없음을 셈), [Cursor Bugbot 글][cursor-bugbot](해결률로 변경을 채택), [Cursor 가이드][cursor-guide](머지 시점에 고쳐졌는지).

## 10. 넣지 않은 것

| 항목 | 이유 |
|---|---|
| 플래그 뒤의 변경을 낮은 위험으로 보기 | [John Kim][john-kim], [Anthropic][anthropic-team], [Vercel][vercel]은 낮게 보지만 사람이나 모델이 판정한다. 등급은 경로와 규모로만 계산한다 |
| 플래그를 켜는 단계의 점검 | 조사한 리뷰 도구 가운데 만든 곳이 없다. 플래그 도구([LaunchDarkly guarded rollouts][launchdarkly])가 맡는다 |
| merge queue | 저장소 설정으로 켜는 기능이다. [open-code-review][ocr]와 [pr-agent][pr-agent]도 다루지 않는다 |

[lite]: https://github.com/jha0313/skills_repo/tree/main/pr-review-lite
[lite-skill]: https://github.com/jha0313/skills_repo/blob/main/pr-review-lite/SKILL.md
[skills-repo-rules]: https://github.com/jha0313/skills_repo/blob/main/CLAUDE.md
[codex-review]: https://github.com/jha0313/skills_repo/tree/main/codex-review
[video]: https://www.youtube.com/watch?v=OuiJiD18ndU
[anthropic-team]: https://claude.dev/blog/solving-code-review-at-anthropic/
[anthropic-sdlc]: https://claude.com/blog/how-anthropic-secures-its-ai-native-software-development-lifecycle
[cc-review]: https://code.claude.com/docs/en/code-review
[cc-review-customize]: https://code.claude.com/docs/en/code-review-customize.md
[cc-review-prs]: https://code.claude.com/docs/en/code-review-pull-requests
[adaptive-thinking]: https://platform.claude.com/docs/en/build-with-claude/adaptive-thinking
[gh-events]: https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows
[gh-review-comments]: https://docs.github.com/en/rest/pulls/comments
[cca-security]: https://github.com/anthropics/claude-code-action/blob/main/docs/security.md
[cc-hooks]: https://code.claude.com/docs/en/hooks
[approvals]: https://code.claude.com/docs/en/approvals.md
[model-migration]: https://platform.claude.com/docs/en/models/opus-5-6/migration-guide
[prompting-opus]: https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompting-claude-opus-5
[cr-opus5]: https://coderabbit.ai/blog/opus-5-model-review
[cc-best]: https://claude.dev/blog/rethinking-claude-code-best-practices/
[anthropic-prs]: https://claude.dev/blog/our-prs-doubled-every-45-days/
[context-short]: https://www.youtube.com/shorts/GFSIR4yogX4
[bugbot-docs]: https://docs.grok.com/build/agents-window/bugbot
[structured]: https://platform.claude.com/docs/en/build-with-claude/structured-outputs
[agentskills]: https://agentskills.io/specification
[anthropics-skills]: https://github.com/anthropics/skills
[codex-gh]: https://learn.chatgpt.com/use-cases/github-code-reviews
[codex-agents]: https://learn.chatgpt.com/docs/agent-configuration/agents-md
[copilot-custom]: https://docs.github.com/en/copilot/tutorials/customize-code-review
[vercel]: https://vercel.com/blog/58-percent-of-prs-in-our-largest-monorepo-merge-without-human-review
[spotify]: https://engineering.atspotify.com/2025/12/feedback-loops-background-coding-agents-part-3
[stripe]: https://stripe.dev/blog/minions-stripes-one-shot-end-to-end-coding-agents
[uber]: https://www.uber.com/blog/ureview/
[cloudflare-review]: https://blog.cloudflare.com/ai-code-review
[cloudflare-deploy]: https://blog.cloudflare.com/safe-change-at-any-scale/
[gitlab-review]: https://docs.gitlab.com/development/code_review/
[gitlab-postdeploy]: https://gitlab.com/gitlab-org/gitlab/-/issues/418834
[google-small]: https://google.github.io/eng-practices/review/developer/small-cls.html
[google-cre]: https://cloud.google.com/blog/products/gcp/reliable-releases-and-rollbacks-cre-life-lessons/
[google-postmortem]: https://sre.google/static/pdf/login_spring17_09_lunney.pdf
[google-bugpred]: https://research.google/pubs/pub41145/
[tricorder]: https://abseil.io/resources/swe-book/html/ch20.html
[autocommenter]: https://arxiv.org/abs/2405.13565
[meta-drs]: https://arxiv.org/abs/2410.06351
[meta-pts]: https://arxiv.org/abs/1810.05286
[meta-radar]: https://arxiv.org/abs/2605.30208
[bytedance]: https://arxiv.org/abs/2501.15134
[aws-rollback]: https://aws.amazon.com/builders-library/ensuring-rollback-safety-during-deployments/
[aws-handsoff]: https://aws.amazon.com/builders-library/automating-safe-hands-off-deployments/
[azure-safe]: https://learn.microsoft.com/azure/well-architected/operational-excellence/safe-deployments
[argo]: https://argo-rollouts.readthedocs.io/en/stable/features/analysis/
[flagger]: https://docs.flagger.app/usage/how-it-works
[k8s-probe]: https://kubernetes.io/docs/tasks/configure-pod-container/configure-liveness-readiness-startup-probes/
[datadog]: https://docs.datadoghq.com/bits_ai/bits_ai_sre/take_action/
[sentry]: https://docs.sentry.io/product/ai-in-sentry/seer/
[incidentio]: https://docs.incident.io/investigations/making-code-changes
[launchdarkly]: https://launchdarkly.com/docs/home/releases/guarded-rollouts
[coderabbit]: https://docs.coderabbit.ai/
[cr-walk]: https://docs.coderabbit.ai/pr-reviews/walkthroughs
[cr-auto]: https://docs.coderabbit.ai/configuration/auto-review
[cr-configuration]: https://docs.coderabbit.ai/reference/configuration
[cr-merge-risk]: https://docs.coderabbit.ai/pr-reviews/merge-risk
[qodo-risk]: https://docs.qodo.ai/code-review/assess-risk-with-blast-radius
[warp-risk]: https://warp.dev/merge-risk
[atlassian-sev]: https://www.atlassian.com/incident-management/kpis/severity-levels
[pagerduty-sev]: https://response.pagerduty.com/before/severity_levels/
[cr-risk]: https://docs.coderabbit.ai/pr-reviews/approval-risk-limits
[cr-skills]: https://github.com/coderabbitai/skills
[cr-config]: https://github.com/coderabbitai/skills/blob/main/skills/coderabbit-config/references/repository-config.md
[tanstack-pr]: https://github.com/TanStack/cli/pull/490
[akash-pr]: https://github.com/akash-network/console/pull/3544
[cursor-approval]: https://cursor.com/docs/approval-agents
[cc-review-video]: https://www.youtube.com/watch?v=ghg9q7ptPtg
[cursor-building]: https://cursor.com/blog/building-bugbot
[cursor-guide]: https://cursor.com/guides/ai-code-review
[cursor-bugbot]: https://cursor.com/blog/bugbot-learning
[greptile-docs]: https://www.greptile.com/docs/code-review/first-pr-review
[greptile-talk]: https://www.youtube.com/watch?v=4UtrRVtUN_g
[john-kim]: https://www.youtube.com/watch?v=b2QkhmQ0sT0
[pocock]: https://www.youtube.com/watch?v=LlgiOCmFG_w
[voss]: https://www.youtube.com/watch?v=_mi3alkqy4s
[lauren-tan]: https://www.youtube.com/watch?v=O_zcc6Xl12g
[pangyo]: https://www.youtube.com/watch?v=2-CvcwEVhRQ
[pr-agent]: https://github.com/qodo-ai/pr-agent
[ocr]: https://github.com/alibaba/open-code-review
[gstack]: https://github.com/garrytan/gstack
[dyad]: https://github.com/dyad-sh/dyad
[getsentry]: https://github.com/getsentry/skills
[wshobson]: https://github.com/wshobson/agents
[trailofbits]: https://github.com/trailofbits/skills
[ex-anthropic]: https://github.com/anthropics/anthropic-sdk-python
[ex-next]: https://github.com/vercel/next.js
[ex-bun]: https://github.com/oven-sh/bun
