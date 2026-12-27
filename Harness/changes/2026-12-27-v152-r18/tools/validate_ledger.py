"""R18 · 三条业务路径联合验收台账校验器（最小实现，纯标准库）。

用法：
    python3 Harness/changes/2026-12-27-v152-r18/tools/validate_ledger.py \
        [--archive Harness/changes/2026-12-27-v152-r18]

校验内容：
1. L1.csv / L2.csv / L3.csv / chain-index.csv / evidence-index.csv 表头与必填列；
2. 状态枚举（通过 / 失败 / 待验 / 经批准不适用）与阶段枚举；
3. 步骤 L1.01–L1.06 / L2.01–L2.06 / L3.01–L3.06 全覆盖；
4. chainId 引用闭合（行 → chain-index；chain-index → 样本链；样本链被引用）；
5. 待验行不得预填会话号 / 运行号 / 执行号 / 案件号 / 问题号（禁止伪造同一 runId）；
6. 通过 / 失败行必须有证据；
7. 归档文档齐备（validateArchive）。

退出码：0 = 全部通过；1 = 存在违规。
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

COMMON_HEADER = [
    "chainId",
    "path",
    "step",
    "sha",
    "environment",
    "switches",
    "role",
    "snapshot",
    "appKey",
    "versionNo",
    "semanticRelease",
    "ruleVersion",
    "sessionId",
    "runId",
    "executionId",
    "caseId",
    "issueId",
    "expected",
    "actual",
    "result",
    "stage",
    "evidence",
    "owner",
    "retest",
]

CHAIN_HEADER = [
    "chainId",
    "path",
    "stepRange",
    "scenario",
    "sampleChainId",
    "appKey",
    "roleAliases",
    "expected",
    "sourceArchives",
    "status",
    "owner",
    "retest",
    "notes",
]

EVIDENCE_HEADER = [
    "evidenceId",
    "category",
    "path",
    "sourceSha",
    "stage",
    "relatedSteps",
    "note",
]

LEDGER_FILES = {"L1.csv": "L1", "L2.csv": "L2", "L3.csv": "L3"}
RESULTS = {"通过", "失败", "待验", "经批准不适用"}
STAGES = {"code_merged", "isolated", "real_joint", "business_signed", "prod_enabled"}
CHAIN_PATHS = {"L1", "L2", "L3", "SAMPLE"}
REQUIRED_ROW_FIELDS = (
    "chainId",
    "path",
    "step",
    "sha",
    "environment",
    "role",
    "expected",
    "actual",
    "result",
    "stage",
    "evidence",
    "owner",
    "retest",
)
PENDING_ID_FIELDS = ("sessionId", "runId", "executionId", "caseId", "issueId")
REQUIRED_DOCS = (
    "baseline.md",
    "design.md",
    "tasks.md",
    "verification.md",
    "rollback.md",
    "summary.md",
    "blockers.md",
    "G1-G5.md",
    "恢复对账.md",
)

STEP_RE = re.compile(r"^L([123])\.0([1-6])$")
SHA_RE = re.compile(r"^[0-9a-f]{7,40}$")
CHAIN_ID_RE = re.compile(r"^R18-CH-[A-Z0-9-]+$")


def _readCsv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        header = list(reader.fieldnames or [])
        rows = [dict(row) for row in reader]
    return header, rows


def _tokens(value: str) -> list[str]:
    raw = (value or "").strip()
    if not raw or raw == "-":
        return []
    return [part.strip() for part in raw.split(";") if part.strip() and part.strip() != "-"]


def _checkHeader(fileName: str, header: list[str], expected: list[str]) -> list[str]:
    if header == expected:
        return []
    return [
        f"{fileName}: 表头不一致（期望 {len(expected)} 列，实际 {len(header)} 列）"
    ]


def validateLedger(archiveDir: Path) -> list[str]:
    """校验 5 个 CSV 台账；不检查归档文档。"""
    errors: list[str] = []

    chainPath = archiveDir / "chain-index.csv"
    if not chainPath.is_file():
        return [f"缺少 {chainPath.name}"]
    chainHeader, chainRows = _readCsv(chainPath)
    errors.extend(_checkHeader("chain-index.csv", chainHeader, CHAIN_HEADER))

    chainIds: set[str] = set()
    sampleChainIds: set[str] = set()
    headerOk = chainHeader == CHAIN_HEADER
    for idx, row in enumerate(chainRows, start=2):
        if not headerOk:
            break
        chainId = (row.get("chainId") or "").strip()
        if not chainId:
            errors.append(f"chain-index.csv:{idx}: chainId 为空")
            continue
        if chainId in chainIds:
            errors.append(f"chain-index.csv:{idx}: chainId 重复 {chainId}")
        chainIds.add(chainId)
        if not CHAIN_ID_RE.match(chainId):
            errors.append(f"chain-index.csv:{idx}: chainId 格式不合法 {chainId}")
        pathKind = (row.get("path") or "").strip()
        if pathKind not in CHAIN_PATHS:
            errors.append(f"chain-index.csv:{idx}: path 非法 {pathKind!r}")
        if pathKind == "SAMPLE":
            sampleChainIds.add(chainId)
        status = (row.get("status") or "").strip()
        if status not in RESULTS:
            errors.append(f"chain-index.csv:{idx}: status 非法 {status!r}")
        for field in ("scenario", "expected", "sourceArchives", "owner", "retest"):
            if not (row.get(field) or "").strip():
                errors.append(f"chain-index.csv:{idx}: {field} 为空")

    referencedChains: set[str] = set()
    referencedSamples: set[str] = set()

    for fileName, pathKind in LEDGER_FILES.items():
        filePath = archiveDir / fileName
        if not filePath.is_file():
            errors.append(f"缺少 {fileName}")
            continue
        header, rows = _readCsv(filePath)
        headerOk = header == COMMON_HEADER
        errors.extend(_checkHeader(fileName, header, COMMON_HEADER))
        if not headerOk:
            continue
        seenSteps: set[str] = set()
        for idx, row in enumerate(rows, start=2):
            prefix = f"{fileName}:{idx}"
            step = (row.get("step") or "").strip()
            match = STEP_RE.match(step)
            if not match:
                errors.append(f"{prefix}: step 非法 {step!r}")
            elif f"L{match.group(1)}" != pathKind:
                errors.append(f"{prefix}: step {step} 不属于 {pathKind}")
            else:
                seenSteps.add(step)

            for field in REQUIRED_ROW_FIELDS:
                if not (row.get(field) or "").strip():
                    errors.append(f"{prefix}: {field} 为空")

            result = (row.get("result") or "").strip()
            if result not in RESULTS:
                errors.append(f"{prefix}: result 非法 {result!r}")
            stage = (row.get("stage") or "").strip()
            if stage not in STAGES:
                errors.append(f"{prefix}: stage 非法 {stage!r}")
            sha = (row.get("sha") or "").strip()
            if sha and not SHA_RE.match(sha):
                errors.append(f"{prefix}: sha 非法 {sha!r}")

            chainId = (row.get("chainId") or "").strip()
            if chainId:
                referencedChains.add(chainId)
                if chainId not in chainIds:
                    errors.append(f"{prefix}: chainId 未在 chain-index.csv 登记 {chainId}")

            for token in _tokens(row.get("snapshot") or ""):
                if token.startswith("R18-CH-"):
                    referencedSamples.add(token)
                    if token not in chainIds:
                        errors.append(f"{prefix}: snapshot 引用未登记链 {token}")

            if result == "待验":
                for field in PENDING_ID_FIELDS:
                    value = (row.get(field) or "").strip()
                    if value not in ("", "-"):
                        errors.append(f"{prefix}: 待验行不得预填 {field}={value!r}")
            if result in {"通过", "失败"} and not (row.get("evidence") or "").strip():
                errors.append(f"{prefix}: {result} 行必须提供 evidence")

        expectedSteps = {f"{pathKind}.0{i}" for i in range(1, 7)}
        missing = sorted(expectedSteps - seenSteps)
        if missing:
            errors.append(f"{fileName}: 缺少步骤 {', '.join(missing)}")

    # chain-index 样本链引用闭合
    for idx, row in enumerate(chainRows, start=2):
        if chainHeader != CHAIN_HEADER:
            break
        for token in _tokens(row.get("sampleChainId") or ""):
            referencedSamples.add(token)
            if token not in chainIds:
                errors.append(f"chain-index.csv:{idx}: sampleChainId 未登记 {token}")
            elif token not in sampleChainIds:
                errors.append(f"chain-index.csv:{idx}: sampleChainId {token} 不是 SAMPLE 链")

    for chainId in sorted(chainIds):
        if chainId in sampleChainIds:
            if chainId not in referencedSamples:
                errors.append(f"chain-index.csv: 样本链未被任何行引用 {chainId}")
        elif chainId not in referencedChains:
            errors.append(f"chain-index.csv: 业务链未被任何 L1/L2/L3 行引用 {chainId}")

    evidencePath = archiveDir / "evidence-index.csv"
    if not evidencePath.is_file():
        errors.append("缺少 evidence-index.csv")
    else:
        evHeader, evRows = _readCsv(evidencePath)
        errors.extend(_checkHeader("evidence-index.csv", evHeader, EVIDENCE_HEADER))
        if evHeader == EVIDENCE_HEADER:
            seenEvidence: set[str] = set()
            for idx, row in enumerate(evRows, start=2):
                evidenceId = (row.get("evidenceId") or "").strip()
                if not evidenceId:
                    errors.append(f"evidence-index.csv:{idx}: evidenceId 为空")
                elif evidenceId in seenEvidence:
                    errors.append(f"evidence-index.csv:{idx}: evidenceId 重复 {evidenceId}")
                seenEvidence.add(evidenceId)
                for field in ("category", "path", "note"):
                    if not (row.get(field) or "").strip():
                        errors.append(f"evidence-index.csv:{idx}: {field} 为空")

    return errors


def validateArchive(archiveDir: Path) -> list[str]:
    errors = validateLedger(archiveDir)
    for name in REQUIRED_DOCS:
        docPath = archiveDir / name
        if not docPath.is_file():
            errors.append(f"缺少归档文档 {name}")
        elif docPath.stat().st_size == 0:
            errors.append(f"归档文档为空 {name}")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="校验 R18 三条业务路径联合验收台账")
    defaultArchive = Path(__file__).resolve().parents[1]
    parser.add_argument("--archive", default=str(defaultArchive), help="归档目录")
    args = parser.parse_args(argv)
    archiveDir = Path(args.archive).resolve()
    errors = validateArchive(archiveDir)
    if errors:
        print(f"R18 台账校验失败（{len(errors)} 项）：", file=sys.stderr)
        for error in errors:
            print(f"  - {error}", file=sys.stderr)
        return 1
    print(f"R18 台账校验通过：{archiveDir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
