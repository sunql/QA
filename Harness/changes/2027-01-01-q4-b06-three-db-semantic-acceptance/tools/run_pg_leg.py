#!/usr/bin/env python3
"""Q4-B06 · PG 腿正式验收运行器（授权实测 2027-01-01）。

只读 backend/.env 的 DATABASE_URL（**绝不打印口令**），构造 PostgreSQL DSN 后调用
`backend/scripts/int06_crossdb_drill.py --dialect postgresql --load --emit-csv ... --compare ...`。

安全守卫（**写死**，防止误连共享 5433）：
  - 仅允许 host ∈ {localhost, 127.0.0.1}
  - 仅允许 port == 5434
  - 仅允许 dbname == qa_metadata_test_q4b06

输出：脱敏命令行、退出码、脚本文本输出（stdout/stderr 合并）。
真实 DSN 只在进程内存在，不写入任何输出；日志中一律显示为
`postgresql://qa_user:<redacted>@localhost:5434/qa_metadata_test_q4b06`。
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

ALLOWED_HOSTS = {"localhost", "127.0.0.1"}
ALLOWED_PORT = 5434
ALLOWED_DB = "qa_metadata_test_q4b06"
ALLOWED_SCHEMES = {"postgresql+asyncpg", "postgresql", "postgres"}

ROOT = Path(__file__).resolve().parents[4]
BACKEND = ROOT / "backend"
ENV_FILE = BACKEND / ".env"
REFERENCE = (
    ROOT
    / "Harness/changes/2026-12-27-v152-int-06/deliverables/pg-reference-digests.json"
)


def readDatabaseUrl() -> str:
    """从 backend/.env 读取 DATABASE_URL；缺失则明确报错。"""
    if not ENV_FILE.is_file():
        raise SystemExit(f"缺少 env 文件：{ENV_FILE}")
    for rawLine in ENV_FILE.read_text(encoding="utf-8").splitlines():
        line = rawLine.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        if key.strip() == "DATABASE_URL":
            return value.strip().strip('"').strip("'")
    raise SystemExit("backend/.env 未定义 DATABASE_URL")


def buildIsolatedDsn() -> tuple[str, str]:
    """校验隔离库守卫后返回 (真实 DSN, 脱敏展示 DSN)。"""
    url = readDatabaseUrl()
    parts = urlsplit(url)
    scheme = parts.scheme.lower()
    if scheme not in ALLOWED_SCHEMES:
        raise SystemExit(f"拒绝：DATABASE_URL scheme 非 PostgreSQL：{scheme}")
    host = parts.hostname or ""
    port = parts.port
    dbname = (parts.path or "").lstrip("/")
    if host not in ALLOWED_HOSTS:
        raise SystemExit(f"拒绝：host 不在守卫白名单内：{host}")
    if port != ALLOWED_PORT:
        raise SystemExit(f"拒绝：port 必须为 {ALLOWED_PORT}（当前 {port}）")
    if dbname != ALLOWED_DB:
        raise SystemExit(f"拒绝：dbname 必须为 {ALLOWED_DB}（当前 {dbname}）")
    realDsn = urlunsplit(("postgresql", parts.netloc, parts.path, parts.query, ""))
    redactedNetloc = f"{parts.username or '?'}:<redacted>@{host}:{port}"
    redactedDsn = urlunsplit(("postgresql", redactedNetloc, parts.path, "", ""))
    return realDsn, redactedDsn


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        raise SystemExit(f"用法：{Path(__file__).name} <输出 CSV 路径>")
    outCsv = Path(argv[1]).resolve()
    if not REFERENCE.is_file():
        raise SystemExit(f"参照摘要文件不存在：{REFERENCE}")

    realDsn, redactedDsn = buildIsolatedDsn()
    python = BACKEND / ".venv/bin/python"
    script = BACKEND / "scripts/int06_crossdb_drill.py"
    if not python.exists() or not script.is_file():
        raise SystemExit("缺少 backend/.venv/bin/python 或 scripts/int06_crossdb_drill.py")

    argvReal = [
        str(python),
        str(script),
        "--dialect",
        "postgresql",
        "--dsn",
        realDsn,
        "--load",
        "--emit-csv",
        str(outCsv),
        "--compare",
        str(REFERENCE),
    ]
    argvShown = [
        ".venv/bin/python",
        "scripts/int06_crossdb_drill.py",
        "--dialect",
        "postgresql",
        "--dsn",
        redactedDsn,
        "--load",
        "--emit-csv",
        str(outCsv),
        "--compare",
        "../" + str(REFERENCE.relative_to(ROOT)),
    ]
    print("$ cd backend && " + " ".join(f"'{a}'" if " " in a else a for a in argvShown))
    sys.stdout.flush()

    completed = subprocess.run(
        argvReal,
        cwd=str(BACKEND),
        capture_output=True,
        text=True,
        check=False,
    )
    sys.stdout.write(completed.stdout)
    sys.stderr.write(completed.stderr)
    sys.stdout.flush()
    sys.stderr.flush()
    print(f"EXIT={completed.returncode}")
    return completed.returncode


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
