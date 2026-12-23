#!/usr/bin/env python3
"""P1-10.T01 开放 API / MCP 映射表导出与对账脚本。

导出四类真实来源并对账到 ``app.services.open_api_registry``：

1. 真实 FastAPI 路由表（``createApp()`` + ``iter_route_contexts``）；
2. OpenAPI（``app.openapi()``）；
3. MCP 工具注册（``mcp.list_tools()``，进程内全量注册）；
4. 外部 MCP 只读白名单（``EXTERNAL_MCP_ALLOWED_TOOLS``）—— 与真实 HTTP
   ``tools/list`` 的逐项一致性由集成测试
   ``test_v14_p110_open_api_mcp.py::test_c05_externalToolsList_excludesWikiWriteTools``
   实测钉住。

对账规则（任一不满足退出码 1）：
- MCP 注册工具集合 == 映射表登记集合；
- ``/api/v1/open/*`` 的每个 (method, path) 都有映射表归属，反之映射表操作都已挂载；
- 写工具 / 未批准项不在外部只读白名单内；
- 外部 MCP 白名单不含两个 Wiki 写工具。

用法（backend/ 下执行）：
    python -m scripts.v14_p110_open_api_inventory --out-dir <dir>

退出码：0 正常；1 对账失败；2 环境/参数错误。
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import sys
from pathlib import Path
from typing import Any

_BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(_BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(_BACKEND_ROOT))

from app.services.open_api_registry import (  # noqa: E402
    EXPOSURE_GATED_READONLY,
    EXTERNAL_MCP_ALLOWED_TOOLS,
    INTERNAL_REST_EXPOSURE,
    KIND_HTTP,
    KIND_MCP_TOOL,
    MCP_HTTP_MOUNT_PATH,
    MCP_TOOL_SPECS,
    OPEN_APP_MCP_TOOL_SPECS,
    OPEN_REST_OPERATIONS,
    OPEN_REST_PATH_PREFIX,
    SIDE_EFFECT_READ,
    SIDE_EFFECT_WRITE,
    SURFACE_HTTP_MOUNT,
    SURFACE_INTERNAL,
    SURFACE_STDIO,
    WIKI_WRITE_TOOLS,
    OperationSpec,
    openOperationByRoute,
)

_CSV_COLUMNS = [
    "surface",
    "protocol",
    "kind",
    "operation_id",
    "method",
    "path",
    "tool_name",
    "version",
    "input",
    "output",
    "scopes",
    "side_effect",
    "audit_event",
    "internal_service",
    "exposure",
    "external_allowed",
    "owner",
    "notes",
]


def _iterRouteContexts(app: Any) -> list[Any]:
    from fastapi.routing import iter_route_contexts

    return list(iter_route_contexts(app.routes))


def _dependencyNames(ctx: Any) -> list[str]:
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


def _routeRow(ctx: Any, method: str) -> dict[str, Any]:
    path = str(ctx.path)
    if path.startswith(OPEN_REST_PATH_PREFIX):
        spec = openOperationByRoute(method, path)
        if spec is None:
            return {
                "surface": SURFACE_HTTP_MOUNT,
                "protocol": "http",
                "kind": KIND_HTTP,
                "operation_id": "",
                "method": method,
                "path": path,
                "tool_name": "",
                "version": "",
                "input": "",
                "output": "",
                "scopes": "",
                "side_effect": "unknown",
                "audit_event": "",
                "internal_service": "",
                "exposure": "UNREGISTERED",
                "external_allowed": "false",
                "owner": "",
                "notes": "开放路由未在 open_api_registry 登记 ⇒ 默认不开放",
                "_violation": f"未登记开放路由: {method} {path}",
            }
        return _specRow(spec, method=method, path=path, surface=SURFACE_HTTP_MOUNT)

    sideEffect = SIDE_EFFECT_READ if method in ("GET", "HEAD") else SIDE_EFFECT_WRITE
    deps = "|".join(_dependencyNames(ctx))
    return {
        "surface": "http-internal",
        "protocol": "http",
        "kind": KIND_HTTP,
        "operation_id": f"internal:{method}:{path}",
        "method": method,
        "path": path,
        "tool_name": "",
        "version": "n/a",
        "input": "",
        "output": f"dependencies={deps}",
        "scopes": "authenticated-user",
        "side_effect": sideEffect,
        "audit_event": "n/a",
        "internal_service": getattr(getattr(ctx, "endpoint", None), "__qualname__", "") or "",
        "exposure": INTERNAL_REST_EXPOSURE,
        "external_allowed": "false",
        "owner": "internal-rest",
        "notes": "既有内部 REST 面（登录鉴权）；不属开放 API，不对外开放",
    }


def _specRow(
    spec: OperationSpec,
    *,
    method: str | None = None,
    path: str | None = None,
    surface: str | None = None,
) -> dict[str, Any]:
    if spec.kind == KIND_MCP_TOOL:
        surfaceValue = "|".join(spec.surfaces)
        protocol = "mcp"
    else:
        surfaceValue = surface or SURFACE_HTTP_MOUNT
        protocol = "http"
    return {
        "surface": surfaceValue,
        "protocol": protocol,
        "kind": spec.kind,
        "operation_id": spec.operationId,
        "method": method or spec.method or "",
        "path": path or spec.path or "",
        "tool_name": spec.toolName or "",
        "version": spec.version,
        "input": spec.inputSummary,
        "output": spec.outputSummary,
        "scopes": "|".join(spec.scopes),
        "side_effect": spec.sideEffect,
        "audit_event": spec.auditEvent,
        "internal_service": spec.internalService,
        "exposure": spec.exposure,
        "external_allowed": "true"
        if (spec.kind == KIND_MCP_TOOL and spec.toolName in EXTERNAL_MCP_ALLOWED_TOOLS)
        or (spec.kind == KIND_HTTP and spec.exposure != "internal-only")
        else ("gated" if spec.exposure == EXPOSURE_GATED_READONLY else "false"),
        "owner": spec.owner,
        "notes": spec.notes,
    }


async def _listRegisteredTools() -> list[str]:
    from app.services.mcp_server import mcp

    tools = await mcp.list_tools()
    return sorted(t.name for t in tools)


def buildInventory(app: Any, *, registeredToolNames: list[str]) -> dict[str, Any]:
    """构造映射行并返回对账违规列表（纯函数，测试可直接调用）。"""
    rows: list[dict[str, Any]] = []
    violations: list[str] = []
    openRoutesSeen: set[tuple[str, str]] = set()

    for ctx in _iterRouteContexts(app):
        path = str(getattr(ctx, "path", "") or "")
        if not path:
            continue
        if path == MCP_HTTP_MOUNT_PATH:
            continue
        methods = sorted(getattr(ctx, "methods", None) or [])
        for method in methods:
            if method in ("HEAD", "OPTIONS"):
                continue
            row = _routeRow(ctx, method)
            violation = row.pop("_violation", None)
            if violation:
                violations.append(violation)
            elif path.startswith(OPEN_REST_PATH_PREFIX):
                openRoutesSeen.add((method, str(path)))
            rows.append(row)

    # Mount：/mcp HTTP 入口（真实存在才登记）
    from starlette.routing import Mount

    mountPaths = {
        path
        for path in (
            getattr(route, "path", None)
            for route in getattr(app.router, "routes", [])
            if isinstance(route, Mount)
        )
        if path
    }
    if MCP_HTTP_MOUNT_PATH in mountPaths or any(
        isinstance(route, Mount) for route in getattr(app.router, "routes", [])
    ):
        rows.append(
            {
                "surface": SURFACE_HTTP_MOUNT,
                "protocol": "mcp",
                "kind": "mcp-mount",
                "operation_id": "mcp_http_mount",
                "method": "POST",
                "path": MCP_HTTP_MOUNT_PATH,
                "tool_name": "",
                "version": "1",
                "input": "JSON-RPC (initialize/tools/list/tools/call)",
                "output": "MCP streamable-http",
                "scopes": "bearer-authenticated",
                "side_effect": "read-only-tools-exposed",
                "audit_event": "none",
                "internal_service": "McpAuthMiddleware + ExternalMcpReadOnlyGuard",
                "exposure": "external-readonly-tools-filtered",
                "external_allowed": "true",
                "owner": "open-api",
                "notes": "外部 HTTP/SSE 仅暴露 EXTERNAL_MCP_ALLOWED_TOOLS；stdio/内部保留全部工具",
            }
        )

    # 映射表里的开放 REST 操作必须都已挂载
    for spec in OPEN_REST_OPERATIONS:
        key = (str(spec.method), str(spec.path))
        if key not in openRoutesSeen:
            violations.append(f"开放操作未挂载: {key[0]} {key[1]}")
            rows.append(_specRow(spec))

    # MCP 工具注册与映射表必须一一对应
    # （INT-05：Wiki MCP 面 10 个 + 开放面 AI 应用 2 个，分两张表登记）
    allMcpSpecs = tuple(MCP_TOOL_SPECS) + tuple(OPEN_APP_MCP_TOOL_SPECS)
    specByName = {spec.toolName: spec for spec in allMcpSpecs if spec.toolName}
    registered = set(registeredToolNames)
    for name in sorted(registered - set(specByName)):
        violations.append(f"MCP 工具未登记归属: {name}")
    for name in sorted(set(specByName) - registered):
        violations.append(f"映射表 MCP 工具未注册: {name}")
    for spec in allMcpSpecs:
        if spec.toolName in registered:
            rows.append(_specRow(spec))

    # 默认不开放约束：写工具/未知副作用不得进外部白名单
    for spec in MCP_TOOL_SPECS:
        if spec.toolName in EXTERNAL_MCP_ALLOWED_TOOLS and spec.sideEffect != SIDE_EFFECT_READ:
            violations.append(f"非只读工具进入外部白名单: {spec.toolName}")
    leakedWrites = sorted(WIKI_WRITE_TOOLS & EXTERNAL_MCP_ALLOWED_TOOLS)
    if leakedWrites:
        violations.append(f"Wiki 写工具进入外部白名单: {leakedWrites}")
    for spec in OPEN_REST_OPERATIONS:
        if spec.sideEffect != SIDE_EFFECT_READ:
            violations.append(f"开放 REST 出现非只读操作: {spec.operationId}")

    return {
        "rows": rows,
        "violations": violations,
        "meta": {
            "appRoutes": sum(1 for r in rows if r["protocol"] == "http"),
            "openRestOperations": len(OPEN_REST_OPERATIONS),
            "mcpToolsRegistered": len(registered),
            "externalMcpAllowedTools": sorted(EXTERNAL_MCP_ALLOWED_TOOLS),
            "surfaces": [SURFACE_HTTP_MOUNT, SURFACE_STDIO, SURFACE_INTERNAL],
            "gitHead": _gitHead(),
            "fastapiVersion": _moduleVersion("fastapi"),
            "fastmcpVersion": _moduleVersion("fastmcp"),
            "pythonVersion": sys.version.split()[0],
            "env": {
                key: os.environ.get(key)
                for key in (
                    "APP_ENV",
                    "ENABLE_WORKFLOW",
                    "ENABLE_SEMANTIC_RELEASE",
                    "ENABLE_KNOWLEDGE_FACADE",
                    "ENABLE_AGENT_ORCHESTRATION",
                )
            },
        },
        "openapi": None,
    }


def _gitHead() -> str | None:
    import subprocess

    try:
        proc = subprocess.run(
            ["git", "-C", str(_BACKEND_ROOT), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return proc.stdout.strip() if proc.returncode == 0 else None
    except Exception:
        return None


def _moduleVersion(name: str) -> str | None:
    try:
        module = __import__(name)
        return getattr(module, "__version__", None)
    except Exception:
        return None


def writeInventory(outDir: Path, inventory: dict[str, Any]) -> tuple[Path, Path]:
    outDir.mkdir(parents=True, exist_ok=True)
    csvPath = outDir / "open-api-map.csv"
    with csvPath.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=_CSV_COLUMNS, lineterminator="\n")
        writer.writeheader()
        for row in inventory["rows"]:
            writer.writerow({key: row.get(key, "") for key in _CSV_COLUMNS})
    jsonPath = outDir / "open-api-map.json"
    payload = {key: inventory[key] for key in ("meta", "violations", "rows")}
    jsonPath.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return csvPath, jsonPath


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="P1-10 T01 open API/MCP 映射表导出")
    parser.add_argument("--out-dir", required=True, help="输出目录")
    parser.add_argument("--no-openapi", action="store_true", help="不导出 OpenAPI JSON")
    args = parser.parse_args(argv)

    try:
        from app.main import createApp

        app = createApp()
    except Exception as exc:  # pragma: no cover - 环境问题
        print(f"[inventory] 构建应用失败: {exc}", file=sys.stderr)
        return 2

    try:
        registered = asyncio.run(_listRegisteredTools())
    except Exception as exc:  # pragma: no cover
        print(f"[inventory] 读取 MCP 工具注册失败: {exc}", file=sys.stderr)
        return 2

    inventory = buildInventory(app, registeredToolNames=registered)
    outDir = Path(args.out_dir)
    writeInventory(outDir, inventory)
    if not args.no_openapi:
        try:
            openapi = app.openapi()
            (outDir / "openapi.json").write_text(
                json.dumps(openapi, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
        except Exception as exc:  # pragma: no cover
            print(f"[inventory] 导出 OpenAPI 失败: {exc}", file=sys.stderr)
            return 2

    violations = inventory["violations"]
    if violations:
        for item in violations:
            print(f"[inventory] VIOLATION: {item}", file=sys.stderr)
        return 1
    print(
        f"[inventory] rows={len(inventory['rows'])} "
        f"mcpTools={inventory['meta']['mcpToolsRegistered']} "
        f"externalAllowed={inventory['meta']['externalMcpAllowedTools']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
