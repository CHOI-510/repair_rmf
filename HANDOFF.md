# A02 · 작업 재개 및 복원

| 항목 | 값 |
|---|---|
| 담당 | A02 · Open-RMF L2 Traffic Integration |
| worktree | `/home/eunjeong/rmf_sprint_A/worktrees/A02` |
| 브랜치 | `local/rmf-l2-20261213` |
| 최초 HEAD | `564c44079486e7fce3ea0822ba70bdafc59d9628` |
| 저장 요청 수신 시 HEAD | `180c516356e1f89d91d48dd1ed7e9d6836bc9f5e` |
| 구현 커밋 | `5edef3133d2ae44cccf66f3f4d34a086f0166d1f` |
| TF 회귀 fixture 커밋 | `62619b6b16ff71847114678d7cb9aba488bd7c9a` |
| 종료 HEAD | 보존 폴더의 `HEAD.txt`, `HANDOFF.md`, `git bundle list-heads a02.bundle`에 기록 |

변경 파일은 본체 `repair_rmf/adapter.py`, `traffic.py`, `schedule_gate.py`, `zone_lanes.py`, `package.xml`, `tests/test_{traffic,pose_status,zone_lanes}.py`, `tools/l2/`, `REPORT.md`, `docs/NEXT_STEPS.md`, 이 파일이다. 보존 폴더의 `changed-files.tsv`에 전체 목록을 기록한다.

## 테스트

- PASS · 본체 단위 23개, L2 단위 8개, Jazzy 패키지 빌드.
- PASS · 실제 RMF Schedule + 본체 Adapter + CPU/TimedFake L2 E2E 8개. 양방향 병목에서 itinerary 충돌, Notice·Conclusion·Ack, 양보 대기 1.20초, 승인 revision으로 재개, 최소 간격 2.278 m 및 두 작업 완료를 확인했다. 이동 중 재협상, Lane Closure, 승인 지연, 종결 지연, 미해결 협상, 취소와 오프라인을 실행했다.
- PASS · 기존 CPU/Fake PoC 1 E2E 5개.
- FAIL 이력 · 초기 재현에서 RMF가 사전 우회를 선택해 협상이 발생하지 않았다. 이후 fixture가 필요시 Schedule에 실제 충돌 itinerary를 제출하도록 수정했고 최종 양방향 PASS는 주입 없이 충돌했다. TF stale 회귀의 첫 실행은 테스트 객체의 로봇 이름 필드가 빠져 실패했다. fixture를 수정한 뒤 본체 단위 23개를 다시 실행했다.
- 미검증 · 협동3 관제 결합 양방향 병목, 실측 그래프, RMF 재시작 시 권한 복원, Isaac/GPU/실장비.

## 보존 파일

보존 폴더는 `/home/eunjeong/rmf_sprint_A/worktrees/A02/evidence/a02-20261213`이다. 다른 컴퓨터에는 이 폴더를 복사한다.

- `a02.bundle`은 최종 A02 브랜치 전체 이력을 담는다. `a02-checkpoint.bundle`은 저장 요청 수신 시점 이력이다.
- `a02-from-base.patch`는 최초 SHA 대비 전체 binary patch다. 새 파일도 포함한다.
- `pre-save-working-tree.patch`, `final-working-tree.patch`는 각각 저장 전·후 미커밋 binary patch다. 두 시점 모두 비어 있다. `pre-save-untracked.paths`, `final-untracked.paths`도 비어 있다. `tf-test-fixture-before-commit.patch`는 회귀 fixture 수정 직전의 미커밋 변경을 보관했다.
- `a02-test-evidence.tar.gz`는 CPU 테스트 원본, PASS/FAIL 콘솔, Schedule/pose 관측 및 빌드 로그를 담는다. 증거와 실행 로그는 로컬 보존 폴더에 둔다.

## 다른 컴퓨터에서 복원

```bash
save=/absolute/path/to/a02-20261213
(cd "$save" && sha256sum -c SHA256SUMS)
git clone --branch local/rmf-l2-20261213 "$save/a02.bundle" repair_rmf-a02
test "$(git -C repair_rmf-a02 rev-parse HEAD)" = "$(cat "$save/HEAD.txt")"
git -C repair_rmf-a02 status --short --branch
```

기준 SHA를 보유한 별도의 복원 worktree에서는 patch로 내용만 복원할 수 있다.

```bash
git worktree add -b local/a02-patch-restore ../repair_rmf-a02-patch 564c44079486e7fce3ea0822ba70bdafc59d9628
git -C ../repair_rmf-a02-patch apply --check "$save/a02-from-base.patch"
git -C ../repair_rmf-a02-patch apply "$save/a02-from-base.patch"
```

## 다음 재개 작업

통합 담당자에게 `a02.bundle`과 [검증 보고서](REPORT.md)를 전달한다. 먼저 기존 FSM 기본값과 협동3 예약·구역 잠금·D7 경계를 유지한 채 관제 포함 CPU/Fake E2E를 재현한다. Strict 동시 주행을 검토할 때는 승인 itinerary를 소비하는 백엔드와 실측 graph가 필요하다.

## A02 후속 세션 · 협동3 예약 계약

재개 기준은 `b5cb25b`, 협동3 읽기 전용 검증 기준은 `6fdbeda302981981e42e6bb790f99a25b081368c`다. 재개 세션의 별도 번들과 패치는 `evidence/a02-resume.3uCZ9V1M/portable`에 있다. 기존 `evidence/a02-20261213`은 이 문서 앞부분에 기록한 이전 세션의 보존본이다. 후속 번들과 SHA-256 체크섬을 사용하면 새 HEAD를 복원할 수 있다. `a02-from-b5cb25b.patch`는 후속 변경분, `a02-from-base.patch`는 최초 `564c440` 기준 전체 패치다.

협동3 회귀 및 RMF 결과는 [NEXT_STEPS](docs/NEXT_STEPS.md)를 참조한다. 다음 명령은 A01 고정 커밋을 별도 디렉터리로 복제하고 실제 Jazzy Schedule 및 CPU Fake로 권한 복구를 재현한다.

```bash
out=$(mktemp -d /tmp/a02-control.XXXXXXXX)
mkdir "$out/coop"
git -C ../A01 archive 6fdbeda302981981e42e6bb790f99a25b081368c | tar -x -C "$out/coop"
docker run --rm --network none --user "$(id -u):$(id -g)" \
  -e HOME=/tmp -e ROS_HOME=/tmp/a02-ros -e PYTHONDONTWRITEBYTECODE=1 \
  -v "$out:/out" -v "$PWD:/rmf:ro" --entrypoint bash repair-rmf:jazzy -c '
    set -eo pipefail
    source /opt/ros/jazzy/setup.bash
    cd /out
    colcon --log-base /out/log build --base-paths /out/coop /rmf \
      --build-base /out/build --install-base /out/install --packages-up-to repair_bringup repair_rmf
    source /out/install/setup.bash
    source /rmf/scripts/env_poc.sh
    unset FASTRTPS_DEFAULT_PROFILES_FILE
    python3 -u /rmf/tests/control_restart_e2e.py /out/restart
  ' 2>&1 | tee "$out/console.log"
```
