# review-skills

에이전트가 PR을 만드는 속도를 사람의 리뷰가 따라가지 못할 때 쓰는 에이전트 스킬 네 개다. PR마다 위험 등급을 매겨 낮은 위험은 자동으로 머지하고, 저장소의 규칙(`REVIEW.md`)으로 리뷰하고, 배포 뒤에는 지켜보다가 되돌린다.

## 설치

Python 3.11 이상과 Git이 필요하다. 실제 PR을 읽거나 리뷰를 게시하려면 로그인된 `gh`도 필요하다.

```bash
npx skills add sena-1212/review-skills                     # 네 개 모두
npx skills add sena-1212/review-skills --skill pr-review   # 하나만
```

수동으로 넣으려면 스킬 폴더를 `~/.claude/skills/<이름>/`에 폴더째 복사한다. `SKILL.md`만 복사하면 스크립트가 빠져 동작하지 않는다.

여기까지 하면 로컬 리뷰를 쓸 수 있다. PR마다 GitHub에서 리뷰와 자동 머지를 돌리려면 대상 저장소에 워크플로를 설치한다. 에이전트에게 "PR 리뷰 설치해 줘"라고 하거나, 이 저장소를 받은 폴더에서 직접 실행한다. `TARGET`은 대상 저장소 경로다.

```bash
python3 -I pr-review-setup/setup.py TARGET --dry-run                              # 무엇이 설치되고 어떤 경로가 HIGH인지 본다
python3 -I pr-review-setup/setup.py TARGET --apply --auto-merge off               # 설치한다 (리뷰와 라벨만)
python3 -I pr-review-setup/setup.py TARGET --apply --update --auto-merge medium   # 며칠 본 뒤 자동 머지를 켠다
```

설치한 뒤 세 가지를 한다.

1. 설치된 파일을 기본 브랜치에 올린다. 워크플로는 기본 브랜치에 있어야 돈다.
2. 저장소 시크릿에 `PR_REVIEW_OPENAI_API_KEY`나 `PR_REVIEW_ANTHROPIC_API_KEY`를 넣는다. Anthropic을 쓰면 저장소 변수 `PR_REVIEW_ANTHROPIC_MODEL`에 모델 이름도 넣는다. PR 제목과 본문, diff, `REVIEW.md`가 그 제공사의 API로 나간다.
3. `REVIEW.md`가 없으면 에이전트에게 "REVIEW.md 만들어 줘"라고 한다. 없어도 리뷰는 돌지만 저장소의 규칙 없이 리뷰한다.

설정은 대상 저장소의 `.github/pr-review/config.json`에서 바꾼다. 자주 바꾸는 값은 `provider`, `sensitive_paths`, `skip_paths`, `skip_bots`이고, 설명은 [pr-review-setup](pr-review-setup/SKILL.md)에 있다. 자동 머지 등급(`auto_merge`)을 `off`에서 올릴 때는 워크플로에 머지 단계가 들어가야 하므로 이 파일을 고치지 말고 위의 `--update` 명령을 쓴다.

새 버전이 나오면 대상 저장소에서 아래 한 줄로 스킬과 워크플로 kit을 함께 갱신한다. 먼저 스킬이 새 버전으로 바뀌고, 그 안의 `setup.py`가 `.github/pr-review/`를 같은 버전으로 맞춘다. 에이전트에게 "리뷰 스킬 업데이트해 줘"라고 해도 된다.

```bash
npx skills update && python3 -I .agents/skills/pr-review-setup/setup.py . --apply --update
```

## 사용법

에이전트에게 이렇게 말한다.

```text
REVIEW.md 만들어 줘
올리기 전에 이 브랜치 리뷰해 줘
이 PR 리뷰해 줘 <PR 주소>
리뷰 규칙 정리해 줘
배포 후 확인해 줘
```

워크플로를 설치한 저장소에 PR을 올리면 다음이 돈다.

1. 바뀐 경로와 규모로 위험 등급을 매기고 `risk:low` / `risk:medium` / `risk:high` 라벨을 단다.
2. 모델이 기본 브랜치의 `REVIEW.md`를 읽고 리뷰한다.
3. 🟢🟠🔴 표, 바뀐 줄의 지적, 접힌 변경 요약을 리뷰로 게시한다.
4. 조건을 모두 만족하면 머지하고, 아니면 사람에게 남긴다.

| 등급 | 해당하는 변경 |
|---|---|
| LOW 🟢 | 문서, 테스트, 스타일만 바꾼 변경 |
| MEDIUM 🟠 | 일반 동작 코드와 설정 변경 |
| HIGH 🔴 | 결제·인증·권한·보안·마이그레이션·시크릿 경로, CI·배포·인프라 파일(Dockerfile, Terraform 등), `sensitive_paths`에 적은 경로, 최근 30일(`incident_days`) 안에 장애나 revert가 있었던 경로, 리뷰 규칙과 설정 파일, 에이전트 설정·훅·스킬(`.claude/`, `.agents/`, `.codex/`, `.mcp.json`), Git 훅(`.husky/`, `.githooks/`) |

HIGH는 항상 사람이 본다. 자동 머지는 아래를 모두 만족할 때만 된다.

- 등급이 `auto_merge`로 허용한 등급 이하다.
- CI가 통과했다.
- 모델 리뷰가 끝났고 판정이 🔴가 아니다.
- 이전 리뷰의 🔴 지적이 남아 있지 않다. 스레드가 열려 있으면 고치거나, resolve한 뒤 워크플로를 다시 실행한다. 줄에 달지 못한 🔴 지적이 있었던 PR은 사람이 확인하고 머지한다.
- 리뷰가 3라운드를 넘지 않았다.

PR에서 도는 CI가 없는 저장소는 성공한 체크가 없어 자동 머지되지 않는다.

## 스킬

| 스킬 | 쓸 때 | 하는 일 |
|---|---|---|
| [pr-review-setup](pr-review-setup/SKILL.md) | 저장소에 리뷰 절차를 처음 붙이거나, 새 버전으로 갱신하거나, 자동 머지 등급을 바꿀 때 | 저장소를 읽어 항상 사람이 볼 경로를 제안하고, 워크플로, 자동 머지 게이트, PR 템플릿, 설정 파일을 설치한다 |
| [pr-review](pr-review/SKILL.md) | PR을 올리기 전이나 올라온 PR을 리뷰할 때 | `REVIEW.md` 기준으로 리뷰해 🟢🟠🔴 표를 내고, 지적을 고친 뒤 다시 리뷰한다 (3라운드까지) |
| [review-md](review-md/SKILL.md) | `REVIEW.md`가 없거나, 장애·리뷰 코멘트가 쌓였거나, 규칙이 길어졌을 때 | 규칙을 만들고, 사람의 코멘트와 장애에서 규칙 후보를 뽑고, 안 쓰는 규칙을 줄인다 |
| [post-deploy-watch](post-deploy-watch/SKILL.md) | 머지된 변경이 배포된 직후 | 헬스 체크를 지켜보다 같은 이상이 3번 연속 확인되면 되돌리고 장애를 기록한다 |

## 알아 둘 점

- **공개 저장소에서는 자동 머지를 조심한다.** 작성자 조건이 없어서 외부 기여자의 PR도 LOW·MEDIUM이고 리뷰가 🔴가 아니면 사람 없이 머지된다. 브랜치 보호를 걸거나 `auto_merge`를 `off`로 둔다.
- **같은 커밋은 한 번만 리뷰한다.** 🔴 판정을 바꾸려면 새 커밋을 올린다.
- **사람이 변경 요청을 남겨도 자동 머지된다.** 멈추려면 `skip_labels`에 적은 라벨을 PR에 붙이거나, 승인 리뷰를 요구하는 브랜치 보호를 건다(이 경우 자동 머지도 승인을 기다린다).

## 라이선스

MIT. 가져온 부분의 출처는 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)에 있다.
