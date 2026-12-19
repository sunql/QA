#!/usr/bin/env python3
"""路由清单工具（D09 · V1.4 启动校验与路由去重）。

**用途**：在**独立进程**里创建真实应用，按「请求方法 + 规范路径 + 依赖名」
统计路由表，输出可复核的 CSV；并可与基线 CSV 做差异对比。

**为什么不能只看 OpenAPI 或 HTTP 次数**：
- OpenAPI 会把**重复注册**的两条同名路径合并成一条（operation id 冲突只给
  warning），看不出「注册了两次」；
- HTTP 次数只能反映**实际被匹配到的那一条**（Starlette 按注册顺序匹配，先注册
  的赢），看不出被遮蔽的那一条丢了哪些依赖。
⇒ 结论必须来自**路由表枚举**：同一 (method, path) 出现 N 次即 N 次注册。

**用法**（在 backend/ 目录下执行）：

    # 全量清单
    python -m scripts.route_inventory --out /tmp/route-baseline.csv

    # 与基线对比（新增 / 移除 / 依赖变化）
    python -m scripts.route_inventory --out /tmp/route-after.csv \\
        --baseline /tmp/route-baseline.csv

    # 只查重复注册（发现重复时退出码 1）
    python -m scripts.route_inventory --check-duplicates

**退出码**：0 = 正常；1 = 发现重复注册（仅 --check-duplicates）；2 = 参数/环境错误。
"""

from __future__ import annotations

import argparse
import csv
import os
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

_BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

_CSV_COLUMNS = [
    "order",
    "method",
    "path",
    "name",
    "endpoint",
    "dependency_names",
    "tags",
    "duplicate_count",
    "duplicate_index",
    "source_fingerprint",
]

# 展开失效守卫下限：枚举到的路由少于这个数说明枚举方式坏了（空集假绿）。
# ⚠️ 与守卫同源（app/tests/unit/test_v14_d09_route_dedup.py 与
# app/tests/integration/test_app_wiring.py 都用 300）—— 工具比守卫宽松会让
# 「同一套枚举在工具里有效、在守卫里失效」⇒ 两边下限必须一致。
_MIN_ENUMERATED_ROUTES = 300


def _importedMainPyPath() -> Path | None:
    """**实际被 import 的** `app.main` 源文件路径。

    ⚠️ 不能用「脚本自身目录下的 app/main.py」（security-review MEDIUM-3）：
    当 `PYTHONPATH` 指向另一份 checkout 时，实际枚举的是**那份**的 main.py，
    而按脚本目录算指纹 ⇒ **指纹撒谎**（正是本工具要解决的问题）。
    ⇒ 指纹必须绑定 `sys.modules["app.main"].__file__`。
    """
    mainModule = sys.modules.get("app.main")
    if mainModule is not None:
        filePath = getattr(mainModule, "__file__", None)
        if filePath:
            return Path(filePath).resolve()
    try:
        import app.main as mainModule

        filePath = getattr(mainModule, "__file__", None)
        if filePath:
            return Path(filePath).resolve()
    except Exception:  # pragma: no cover - app 不可导入
        return None
    return None


def _sourceFingerprint() -> str:
    """来源指纹：`main.py` 内容的 sha256 前 12 位。

    为什么不用 git SHA：本次 D09 归档里有一份「修前」清单是用**临时检出**的
    旧 `main.py` 生成的 —— 那时 git SHA 仍指向新提交，**指纹会撒谎**。
    ⇒ 指纹必须绑定**实际被枚举的那份 main.py 内容**（`_importedMainPyPath()`）。
    """
    import hashlib

    mainPy = _importedMainPyPath()
    if mainPy is None:
        return "unknown"
    try:
        digest = hashlib.sha256(mainPy.read_bytes()).hexdigest()
    except OSError:  # pragma: no cover - 文件不可读
        return "unknown"
    return f"main.py:{digest[:12]}"


def _metaPayload() -> dict[str, Any]:
    """清单的来源元数据（写进 `<out>.meta.json`）。

    目的：事后能自证「这份清单是哪份 checkout、哪份 main.py、什么环境产出的」——
    清单一旦流到下游（D07/C03）就再也回不到生成现场。

    ⚠️ **不写绝对路径**（security-review MEDIUM-4）：绝对路径会把开发者用户名
    与本地目录结构带进版本库。路径一律**相对 backend 根目录**；内容身份
    由 `main_py_sha256` 承担。
    """
    import hashlib
    import subprocess

    mainPy = _importedMainPyPath()
    mainPyRelPath = None
    if mainPy is not None:
        try:
            mainPyRelPath = str(mainPy.relative_to(_BACKEND_ROOT))
        except ValueError:
            mainPyRelPath = mainPy.name
    payload: dict[str, Any] = {
        "source_fingerprint": _sourceFingerprint(),
        "main_py_relpath": mainPyRelPath,
        "fastapi_version": None,
        "app_version": None,
        "python_version": sys.version.split()[0],
        "git_sha": None,
        "git_dirty": None,
        "env": {
            key: os.environ.get(key)
            for key in ("APP_ENV", "ENABLE_WORKFLOW", "ENABLE_SEMANTIC_RELEASE",
                        "ENABLE_KNOWLEDGE_FACADE", "ENABLE_AGENT_ORCHESTRATION")
        },
    }
    if mainPy is not None:
        try:
            payload["main_py_sha256"] = hashlib.sha256(mainPy.read_bytes()).hexdigest()
        except OSError:  # pragma: no cover
            payload["main_py_sha256"] = None
    try:
        import fastapi

        payload["fastapi_version"] = fastapi.__version__
    except Exception:  # pragma: no cover
        pass
    try:
        from app import __version__ as appVersion

        payload["app_version"] = appVersion
    except Exception:  # pragma: no cover
        pass
    try:
        result = subprocess.run(
            ["git", "-C", str(_BACKEND_ROOT), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        if result.returncode == 0:
            payload["git_sha"] = result.stdout.strip()
        dirty = subprocess.run(
            ["git", "-C", str(_BACKEND_ROOT), "status", "--porcelain",
             "app/main.py"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        payload["git_dirty"] = bool(dirty.stdout.strip())
    except Exception:  # pragma: no cover - git 不可用
        pass
    return payload


def _iterRouteContexts(app: Any) -> list[Any]:
    """展平出应用全部路由的**生效**上下文。

    ⚠️ FastAPI >= 0.141：include_router 的结果被包成 `_IncludedRouter`，
    `app.routes` 不再是 flat 的 APIRoute 列表 ⇒ 必须用公开的
    `iter_route_contexts()` 展平，否则枚举到的是空集（假绿）。
    """
    from fastapi.routing import iter_route_contexts

    return list(iter_route_contexts(app.routes))


def _dependencyNames(ctx: Any) -> list[str]:
    """取生效路由的**全部**依赖名（含嵌套子依赖）。

    ⚠️ 必须读 `ctx.dependant`（生效依赖树），不能读 `ctx.route.dependant`：
    后者是**原始** APIRoute 的依赖树，不含 include_router 传入的路由级依赖
    （mustChangePasswordGuard / rateLimitDep / getDataAccessScope）。
    """
    names: list[str] = []

    def _walk(dependant: Any) -> None:
        for sub in getattr(dependant, "dependencies", None) or []:
            call = getattr(sub, "call", None)
            name = getattr(call, "__name__", None) or getattr(call, "__qualname__", None)
            if name:
                names.append(str(name))
            _walk(sub)

    dependant = getattr(ctx, "dependant", None)
    if dependant is not None:
        _walk(dependant)
    return names


def _endpointRef(ctx: Any) -> str:
    endpoint = getattr(ctx, "endpoint", None)
    module = getattr(endpoint, "__module__", "") or ""
    qualname = getattr(endpoint, "__qualname__", "") or getattr(ctx, "name", "") or ""
    return f"{module}:{qualname}"


def _buildApp() -> Any:
    """构建真实应用（`app.main.createApp()`）。

    调用方保证在**独立进程**中运行本脚本 ⇒ 模块级缓存（getSettings 的
    lru_cache、limiter 计数）不跨用例串味。
    """
    from app.main import createApp

    return createApp()


def collectRoutes(app: Any) -> list[dict[str, Any]]:
    """枚举路由表并按 (method, 规范路径) 标注重复次数。"""
    contexts = _iterRouteContexts(app)
    rows: list[dict[str, Any]] = []
    fingerprint = _sourceFingerprint()
    for order, ctx in enumerate(contexts):
        path = ctx.path
        if not path:
            # Mount / 非 APIRoute（无 path 的包装层）不计入 API 路由表。
            continue
        methods = sorted(ctx.methods or [])
        deps = _dependencyNames(ctx)
        for method in methods:
            rows.append(
                {
                    "order": order,
                    "method": method,
                    "path": path,
                    "name": ctx.name or "",
                    "endpoint": _endpointRef(ctx),
                    "dependency_names": "|".join(deps),
                    "tags": "|".join(sorted(getattr(ctx, "tags", None) or [])),
                    "source_fingerprint": fingerprint,
                }
            )

    if len(rows) < _MIN_ENUMERATED_ROUTES:
        raise RuntimeError(
            f"仅枚举到 {len(rows)} 条 API 路由（下限 {_MIN_ENUMERATED_ROUTES}）—— "
            "路由枚举方式已失效（FastAPI include_router 结构变化），本工具会空集假绿"
        )

    counter: dict[tuple[str, str], int] = defaultdict(int)
    for row in rows:
        counter[(row["method"], row["path"])] += 1
    seen: dict[tuple[str, str], int] = defaultdict(int)
    for row in rows:
        key = (row["method"], row["path"])
        seen[key] += 1
        row["duplicate_count"] = counter[key]
        row["duplicate_index"] = seen[key]
    return rows


def _writeCsv(rows: list[dict[str, Any]], outPath: str) -> None:
    with open(outPath, "w", newline="", encoding="utf-8") as fh:
        # lineterminator="\n"：csv 默认写 CRLF ⇒ `git diff --check` 会把
        # 每行判成「trailing whitespace」⇒ 交付物无法通过仓库的空白门禁。
        writer = csv.DictWriter(fh, fieldnames=_CSV_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in _CSV_COLUMNS})


def _writeMeta(outPath: str) -> str:
    """写来源元数据 sidecar（`<out>.meta.json`），返回其路径。"""
    import json

    metaPath = f"{outPath}.meta.json"
    with open(metaPath, "w", encoding="utf-8") as fh:
        json.dump(_metaPayload(), fh, ensure_ascii=False, indent=2, sort_keys=True)
    return metaPath


def _readCsv(path: str) -> list[dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _baselineFingerprint(baselineRows: list[dict[str, str]]) -> str:
    """从基线 CSV 里取来源指纹（取第一条非空值；旧版 CSV 无此列则回退 unknown）。"""
    for row in baselineRows:
        value = str(row.get("source_fingerprint", "") or "")
        if value:
            return value
    return "unknown"


def diffRoutes(baseline: list[dict[str, str]], current: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """按 (method, path) 对比基线与当前；返回差异行（新增 / 移除 / 依赖变化）。"""

    def _index(rows: list[dict[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
        indexed: dict[tuple[str, str], dict[str, Any]] = {}
        for row in rows:
            key = (str(row["method"]), str(row["path"]))
            # 同一 key 有多条（重复注册）时合并依赖集合，避免「重复数变化」被
            # 误报成「新增路由」。
            if key in indexed:
                prev = indexed[key]
                prevDeps = set(str(prev["dependency_names"]).split("|")) - {""}
                curDeps = set(str(row["dependency_names"]).split("|")) - {""}
                prev["dependency_names"] = "|".join(sorted(prevDeps | curDeps))
                prev["_count"] = int(prev.get("_count", 1)) + 1
            else:
                indexed[key] = {**row, "_count": 1}
        return indexed

    baseIndex = _index(baseline)
    curIndex = _index(current)
    diffs: list[dict[str, Any]] = []

    for key in sorted(set(baseIndex) | set(curIndex)):
        base = baseIndex.get(key)
        cur = curIndex.get(key)
        method, path = key
        if base is None:
            diffs.append({"change": "added", "method": method, "path": path,
                          "baseline_dependencies": "", "current_dependencies": str(cur["dependency_names"]),
                          "baseline_count": 0, "current_count": int(cur.get("_count", 1))})
            continue
        if cur is None:
            diffs.append({"change": "removed", "method": method, "path": path,
                          "baseline_dependencies": str(base["dependency_names"]), "current_dependencies": "",
                          "baseline_count": int(base.get("_count", 1)), "current_count": 0})
            continue
        baseDeps = str(base["dependency_names"])
        curDeps = str(cur["dependency_names"])
        baseCount = int(base.get("_count", 1))
        curCount = int(cur.get("_count", 1))
        if baseDeps != curDeps or baseCount != curCount:
            diffs.append({"change": "changed", "method": method, "path": path,
                          "baseline_dependencies": baseDeps, "current_dependencies": curDeps,
                          "baseline_count": baseCount, "current_count": curCount})
    return diffs


def _findDuplicates(rows: list[dict[str, Any]]) -> list[tuple[str, str, int]]:
    counter: dict[tuple[str, str], int] = defaultdict(int)
    for row in rows:
        counter[(str(row["method"]), str(row["path"]))] += 1
    return [(m, p, c) for (m, p), c in sorted(counter.items()) if c > 1]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="路由清单与重复注册检查（D09）")
    parser.add_argument("--out", help="输出 CSV 路径（路由清单）")
    parser.add_argument("--baseline", help="基线 CSV 路径；给出后输出差异行")
    parser.add_argument("--diff-out", help="差异 CSV 路径（配合 --baseline）")
    parser.add_argument("--check-duplicates", action="store_true",
                        help="发现重复注册时以退出码 1 结束")
    parser.add_argument("--quiet", action="store_true", help="只输出摘要")
    args = parser.parse_args(argv)

    # 隔离：清掉可能污染路由表的环境开关（ENABLE_WORKFLOW 等）由调用方决定，
    # 本工具**不**自行改写 —— 开关对照由调用方分别用不同环境变量跑两次。
    os.environ.setdefault("APP_ENV", "development")

    try:
        app = _buildApp()
    except Exception as exc:  # pragma: no cover - 环境不可用
        print(f"[route_inventory] 创建应用失败：{exc}", file=sys.stderr)
        return 2

    rows = collectRoutes(app)
    duplicates = _findDuplicates(rows)
    fingerprint = _sourceFingerprint()

    if args.out:
        _writeCsv(rows, args.out)
        metaPath = _writeMeta(args.out)
        if not args.quiet:
            print(
                f"[route_inventory] 路由清单已写入 {args.out}（{len(rows)} 条 API 路由）"
            )
            print(f"[route_inventory] 来源元数据：{metaPath}（指纹 {fingerprint}）")

    if args.baseline:
        baselineRows = _readCsv(args.baseline)
        diffs = diffRoutes(baselineRows, rows)
        if args.diff_out:
            with open(args.diff_out, "w", newline="", encoding="utf-8") as fh:
                writer = csv.DictWriter(
                    fh,
                    fieldnames=["change", "method", "path", "baseline_dependencies",
                                "current_dependencies", "baseline_count", "current_count",
                                "baseline_fingerprint", "current_fingerprint"],
                    lineterminator="\n",
                )
                writer.writeheader()
                for diff in diffs:
                    row = dict(diff)
                    row["baseline_fingerprint"] = _baselineFingerprint(baselineRows)
                    row["current_fingerprint"] = fingerprint
                    writer.writerow(row)
            metaPath = _writeMeta(args.diff_out)
            if not args.quiet:
                print(f"[route_inventory] 路由差异已写入 {args.diff_out}（{len(diffs)} 行差异）")
                print(f"[route_inventory] 来源元数据：{metaPath}")
        else:
            for diff in diffs:
                print(f"{diff['change']:8s} {diff['method']:6s} {diff['path']}")
        if not args.quiet:
            print(f"[route_inventory] 差异行数：{len(diffs)}")

    print(f"[route_inventory] API 路由数={len(rows)} 重复注册组={len(duplicates)}")
    print(f"[route_inventory] 来源指纹={fingerprint}")
    for method, path, count in duplicates:
        print(f"  DUP {method} {path} × {count}")

    if args.check_duplicates and duplicates:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
