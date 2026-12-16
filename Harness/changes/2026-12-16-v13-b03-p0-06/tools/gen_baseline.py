#!/usr/bin/env python3
"""B03（P0-06 · V1.3）基线生成器：比对「实际 CI 作业 / 测试节点」与核心集合定义。

口径与 `.github/workflows/ci.yml` **严格一致**：

  - unit 分片：**路径稳定哈希**（`backend/app/utils/ci_shard.py::assignShard`，4 分片）
    —— 加删一个文件**不会**移动其它文件的归属；
  - integration 分片：**排序后下标 mod 4**
    （`find app/tests/integration -name 'test_*.py' -print0 | sort -z` 后 `i += 4`）
    —— `integration/` 有跨文件副作用，**刻意不改哈希**（见 `ci.yml:379-383`）；
  - 核心集成节点：**pytest `--collect-only` 的真实节点 id**（不是文件清单）。

输出 `baseline.csv`（列与 `2026-12-14-p0-06-batch1/baseline.csv` 同款）：
`kind,job,shard,node,depends_on,timeout_min,baseline_status,notes`

用法（仓库根目录）：

    # 1) 先收核心节点（真实收集）
    cd backend && uv run python -m pytest --collect-only -q $(python3 -c \
      "import json; print(' '.join(json.load(open('../.github/ci-core-test-set.json'))['coreIntegrationTests']))") \
      > /tmp/core_collect.txt
    # 2) 生成基线
    cd .. && python3 Harness/changes/2026-12-16-v13-b03-p0-06/tools/gen_baseline.py \
      . Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv /tmp/core_collect.txt
"""

from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

SHARD_COUNT = 4


def _ciJobs(workflow: Path) -> list[dict[str, object]]:
    """从 ci.yml 读出 9 个作业（3 个 job × 4 分片）与依赖 / 超时。"""
    text = workflow.read_text(encoding="utf-8")
    jobs: list[dict[str, object]] = []

    frontend = re.search(r"  frontend:\n(.*?)(?=\n  [a-z-]+:\n)", text, re.S)
    if frontend:
        body = frontend.group(1)
        jobs.append(
            {
                "name": "Frontend / typecheck + coverage",
                "shard": "-",
                "depends_on": "node22,npm",
                "timeout_min": int(re.search(r"timeout-minutes: (\d+)", body).group(1)),
            }
        )

    unit = re.search(r"  backend-unit:\n(.*?)(?=\n  backend-integration:\n)", text, re.S)
    integration = re.search(r"  backend-integration:\n(.*?)(?=\Z)", text, re.S)
    for key, match in (("unit", unit), ("integration", integration)):
        if match is None:
            continue
        block = match.group(1)
        timeout = int(re.search(r"timeout-minutes: (\d+)", block).group(1))
        depends = "postgres,neo4j" if key == "unit" else "postgres,neo4j,milvus,minio"
        label = "Backend / unit shard" if key == "unit" else "Backend / integration shard"
        for shard in range(SHARD_COUNT):
            jobs.append(
                {
                    "name": f"{label} {shard}",
                    "shard": shard,
                    "depends_on": depends,
                    "timeout_min": timeout,
                }
            )
    return jobs


def _unitFiles(backend: Path) -> list[str]:
    root = backend / "app" / "tests" / "unit"
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("test_*.py"))


def _integrationFiles(backend: Path) -> list[str]:
    """与 CI 的 `find app/tests/integration -name 'test_*.py' -print0 | sort -z` 同款。"""
    root = backend / "app" / "tests" / "integration"
    return sorted(p.relative_to(backend).as_posix() for p in root.rglob("test_*.py"))


def main() -> int:
    if len(sys.argv) != 4:
        print(__doc__)
        return 2
    repoRoot = Path(sys.argv[1]).resolve()
    outCsv = Path(sys.argv[2])
    collectOut = Path(sys.argv[3])
    backend = repoRoot / "backend"
    sys.path.insert(0, str(backend))
    from app.utils.ci_shard import assignShard  # noqa: PLC0415

    jobs = _ciJobs(repoRoot / ".github" / "workflows" / "ci.yml")
    coreSet = json.loads(
        (repoRoot / ".github" / "ci-core-test-set.json").read_text(encoding="utf-8")
    )
    coreSuites = list(coreSet["coreIntegrationTests"])

    units = _unitFiles(backend)
    integrations = _integrationFiles(backend)

    collected = [
        line.strip()
        for line in collectOut.read_text(encoding="utf-8").splitlines()
        if line.strip().startswith("app/tests/") and "::" in line
    ]

    def integrationShard(path: str) -> int:
        return integrations.index(path) % SHARD_COUNT

    rows: list[dict[str, object]] = []
    for job in jobs:
        rows.append(
            {
                "kind": "job",
                "job": job["name"],
                "shard": job["shard"],
                "node": "",
                "depends_on": job["depends_on"],
                "timeout_min": job["timeout_min"],
                "baseline_status": "static",
                "notes": "期望作业（本轮未拉远程三轮 CI ⇒ B03.04 待跑）",
            }
        )
    for suite in coreSuites:
        path = f"app/tests/integration/{Path(suite).name}"
        shard = integrationShard(path)
        rows.append(
            {
                "kind": "core-suite",
                "job": f"Backend / integration shard {shard}",
                "shard": shard,
                "node": path,
                "depends_on": "postgres,neo4j,milvus,minio",
                "timeout_min": 120,
                "baseline_status": "static",
                "notes": "核心集成套件（coreIntegrationTests）",
            }
        )
    for node in collected:
        path = node.split("::", 1)[0]
        shard = integrationShard(path)
        rows.append(
            {
                "kind": "core-node",
                "job": f"Backend / integration shard {shard}",
                "shard": shard,
                "node": node,
                "depends_on": "postgres,neo4j,milvus,minio",
                "timeout_min": 120,
                "baseline_status": "static",
                "notes": "核心集成节点（pytest --collect-only 实收）",
            }
        )
    for relative in units:
        shard = assignShard(relative, SHARD_COUNT)
        rows.append(
            {
                "kind": "unit-file",
                "job": f"Backend / unit shard {shard}",
                "shard": shard,
                "node": f"app/tests/unit/{relative}",
                "depends_on": "postgres,neo4j",
                "timeout_min": 90,
                "baseline_status": "static",
                "notes": "unit 全量（按路径稳定哈希分片）",
            }
        )

    outCsv.parent.mkdir(parents=True, exist_ok=True)
    with outCsv.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "kind",
                "job",
                "shard",
                "node",
                "depends_on",
                "timeout_min",
                "baseline_status",
                "notes",
            ],
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerows(rows)

    unitCounts: dict[int, int] = {i: 0 for i in range(SHARD_COUNT)}
    for relative in units:
        unitCounts[assignShard(relative, SHARD_COUNT)] += 1
    integrationCounts: dict[int, int] = {i: 0 for i in range(SHARD_COUNT)}
    for path in integrations:
        integrationCounts[integrationShard(path)] += 1
    print(f"unit files: {len(units)} per shard: {unitCounts}")
    print(f"integration files: {len(integrations)} per shard: {integrationCounts}")
    print(f"core suites: {len(coreSuites)} core nodes: {len(collected)}")
    print(f"rows written: {len(rows)} → {outCsv}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
