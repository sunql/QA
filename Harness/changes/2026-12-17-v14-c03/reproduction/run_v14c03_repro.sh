#!/usr/bin/env bash
# C03 · V1.4 复现脚本（研究任务租约与实例恢复）
#
# 用法：
#   LOCK_WRAPPER=/tmp/qa_pytest_lock.py bash run_v14c03_repro.sh [worktree_backend_dir]
#
# 做什么：
#   1) 在**当前代码**上跑复现用例 ⇒ 期望 GREEN（exit 0）：修法有效；
#   2) 把四个实现文件临时回退到**基线版本**（默认 85d10606，D09 合入后、C03 开工前）
#      ⇒ 同一份复现用例 ⇒ 期望 RED（exit 1）：这就是缺陷本身；
#   3) 无论成败都**恢复**实现文件（trap 兜底）。
#
# ⚠️ 只读业务语义：只连**专用测试库**（qa_metadata_test_v14c03），不连生产、不外发。
set -euo pipefail

# ⚠️ 先把脚本自身目录解析成**绝对路径**（后面会 cd，相对路径会失效）
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

BACKEND_DIR="${1:-}"
if [[ -z "${BACKEND_DIR}" ]]; then
  BACKEND_DIR="$(cd "${SCRIPT_DIR}/../../../.." && pwd)/backend"
fi
REPO_ROOT="$(cd "${BACKEND_DIR}/.." && pwd)"
cd "${BACKEND_DIR}"

BASELINE_REF="${BASELINE_REF:-85d10606}"
REPRO_SRC="${SCRIPT_DIR}/test_c03_repro_live_task_reaped.py"
REPRO_DST="${BACKEND_DIR}/app/tests/integration/research/test_c03_repro_live_task_reaped.py"
# ⚠️ 仓库根相对路径（git checkout 从 REPO_ROOT 执行）
IMPL_FILES=(
  backend/app/services/research_task_service.py
  backend/app/services/research_session_service.py
  backend/app/api/v1/research.py
  backend/app/main.py
)

# ⚠️ 专用测试库（**只**指本包自己的库；换库名时必须同步改这里）
export TEST_DATABASE_URL="${TEST_DATABASE_URL:-postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v14c03}"
export DATABASE_URL="${DATABASE_URL:-${TEST_DATABASE_URL}}"
export TEST_NEO4J_URI="${TEST_NEO4J_URI:-bolt://localhost:7688}"
export NEO4J_URI="${NEO4J_URI:-bolt://localhost:7688}"
export MILVUS_TEST_DB_NAME="${MILVUS_TEST_DB_NAME:-qa_v14c03}"

PY="./.venv/bin/python"
[[ -x "${PY}" ]] || PY="python3"

# ⚠️ 同机多线跑 pytest 必须串行（fcntl 锁）：设置 LOCK_WRAPPER=/tmp/qa_pytest_lock.py
LOCK_WRAPPER="${LOCK_WRAPPER:-}"
run_pytest() {
  cd "${BACKEND_DIR}"
  if [[ -n "${LOCK_WRAPPER}" && -f "${LOCK_WRAPPER}" ]]; then
    python3 "${LOCK_WRAPPER}" "${PY}" -m pytest "$@"
  else
    "${PY}" -m pytest "$@"
  fi
}

cleanup() {
  git -C "${REPO_ROOT}" checkout HEAD -- "${IMPL_FILES[@]}" 2>/dev/null || true
  git -C "${REPO_ROOT}" reset -q -- "${IMPL_FILES[@]}" 2>/dev/null || true
  rm -f "${REPRO_DST}"
  cd "${BACKEND_DIR}"
}
trap cleanup EXIT

cleanup   # 先清掉可能残留的旧复现文件 / 旧实现

echo "=== 0/3 准备复现文件 → ${REPRO_DST} ==="
cp "${REPRO_SRC}" "${REPRO_DST}"

echo
echo "=== 1/3 当前代码（修复后）⇒ 期望 GREEN ==="
set +e
run_pytest -q -p no:randomly "${REPRO_DST}"
GREEN_EXIT=$?
set -e
echo "修复后退出码=${GREEN_EXIT}（0=绿 / 1=红）"

echo
echo "=== 2/3 回退到基线 ${BASELINE_REF} ⇒ 期望 RED（这就是缺陷） ==="
git -C "${REPO_ROOT}" checkout "${BASELINE_REF}" -- "${IMPL_FILES[@]}"
set +e
run_pytest -q -p no:randomly "${REPRO_DST}"
RED_EXIT=$?
set -e
echo "基线退出码=${RED_EXIT}（期望非 0 = 缺陷复现）"

echo
echo "=== 3/3 恢复实现文件 ==="
git -C "${REPO_ROOT}" checkout HEAD -- "${IMPL_FILES[@]}"
git -C "${REPO_ROOT}" reset -q -- "${IMPL_FILES[@]}"
rm -f "${REPRO_DST}"
git -C "${REPO_ROOT}" status --short -- "${IMPL_FILES[@]}"

echo
echo "结论：修复后=${GREEN_EXIT}（期望 0） / 基线=${RED_EXIT}（期望非 0）"
if [[ "${GREEN_EXIT}" -eq 0 && "${RED_EXIT}" -ne 0 ]]; then
  echo "⇒ 缺陷复现 + 修复闭环成立"
  exit 0
fi
echo "⇒ ⚠️ 闭环不成立（修复后必须绿、基线必须红）"
exit 1
