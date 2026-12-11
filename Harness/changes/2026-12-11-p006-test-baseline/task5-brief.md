# Task 5 (T5): 核心测试集合 + main 直推门禁

> P0-06 的最后一项。裁决已定（2026-12-11）：
> ① **核心集合** = backend unit 分片全集 + integration 的 ACL/导出/守卫套件 + frontend 全量；
> ② **main 直推也过门禁裁决**（admin 直推也应见红）。

## 现状（已核查）

- `.github/workflows/ci.yml`：frontend typecheck+coverage、backend unit 4 分片、integration 4 分片
  （各自独立 runner + 独立库，空分片防假绿守卫已在）。
- `.github/workflows/merge-gate.yml`：`workflow_run` 触发，**只判 PR**：
  `if: github.event.workflow_run.event == 'pull_request'`；main 的 push run 被当作
  **基线**（不是被裁决对象）。
- `backend/app/utils/ci_failure_set.py`：已支持 `--base-run` / `--pr-run` 两 run 对比
  ⇒ **main push 裁决可复用同一工具**：base = 上一次 main 的 push run，pr = 本次 main push run。
- `backend/app/utils/ci_judge.py` + `ci_pytest_log.py`：完成标记协议、空分片假绿守卫、
  失败集合对差。
- `.github/ci-known-flaky-tests.json`：已知抖动白名单（当前 `{"entries": []}`）⇒
  **环境红的归档位置已存在**，不必新建机制。

## 要做的事

### 1. 圈定「核心集合」并写成可执行的定义

- 在仓库里落一份**机器可读**的核心集合定义（建议
  `.github/ci-core-test-set.json`），内容：每个 job / 分片是否属于核心集合，
  以及**核心集合必须零红**的判定。
- 核心集合的构成（裁决）：
  - backend **unit 全部分片**（已是 CI 的 job）⇒ 核心；
  - backend **integration**：仅 **ACL / 导出 / 守卫** 相关套件属核心
    （当前相关文件：`test_data_permission_api.py`、`test_table_acl_end_to_end.py`、
    `test_agent_tool_acl.py`、`test_export_pdf_api.py`、`test_session_guard_api.py`、
    `test_agent_scheduler_identity.py`、`test_l0_entry_guards.py`、
    `test_data_permission_feature_access.py` 等——**按实际存在者核对**，别照抄本清单）；
  - frontend **全量**。
- 定义要能被 CI 读到 ⇒ 核心集合的失败 ⇒ **阻止合并**（不只是"记录"）。

### 2. main 直推也过裁决

- 在 `merge-gate.yml` 增加对 **`event == 'push'` 且分支是 main** 的裁决路径：
  - base = **上一次** main 的 push run（同一完成标记协议、已完成），
  - pr = 本次 main 的 push run，
  - 用同一个 `ci_failure_set` 工具算失败集合对差 ⇒ **净新增失败 ⇒ 红**。
  - ⚠️ 第一次执行没有"上一次 main run" ⇒ 明确处理（跳过并记录"无基线"，**不得**当成通过）。
  - ⚠️ `workflow_run` 的语义：main 的 push run 触发时，**同一个 run** 既是"基线"又是
    "被裁决对象"吗？不是——基线是**更早**完成的那次。选基线的规则必须与 PR 侧一致
    （PR 侧规则见 workflow 注释：「PR 的 CI 事件派发之前 main 上最新完成的 push run」）。
    main 侧的对应规则是「**本次 push run 之前**最近完成的 main push run」。
- 裁决结果怎么呈现：main 是直推 ⇒ 没有 PR check 可挂 ⇒ 至少要
  ① 在 workflow 结论里红；② 落一份可查的报告（与 PR 侧同工具同格式）；
  ③ **不要**阻止 push 本身（已发生），但要让 admin 看得见。

### 3. 环境红白名单

- 把普查确认的**环境红**（B-1：embedding/LLM 不在线导致的连锁失败）登记进
  `.github/ci-known-flaky-tests.json` 的 `entries`（格式照工具的解析代码
  `backend/app/utils/ci_failure_set.py` 里 `_parseWhitelist`/默认路径实现），
  ⇒ 失败集合对差时这些不再算"净新增"。
- ⚠️ **只登记确证由环境造成的**；代码缺陷（如本次发现的 pause_code 约束漏同步）
  **不得**进白名单。

### 4. 文档

- 在本目录写 `core-set.md`：核心集合的构成、为什么这样圈、main 直推裁决的
  规则与限制、已知环境红清单。

## 约束

- **不改 CI 的分片框架**（空分片假绿守卫、防抖白名单、完成标记协议都已就位）。
- **不放宽断言**；白名单只登记环境类失败，且要写明证据。
- 改 workflow 后至少本地验证 YAML 语法与脚本调用参数自洽（`ci_failure_set.py --help`、
  `ci_judge.py` 的入参）。
- 仓库根 `.github/` 下的文件改动**会被 PR 触发 `--allow-ci-changes` 逻辑** ⇒
  在 PR 描述里注明"改了 CI 相关文件"（工具的既有约定）。
- ruff/前端检查：本次只动 `.github/` + 文档 + 可能一个 JSON ⇒ 无需跑前端套件；
  但**不要**顺手改 backend 代码。

## 报告

写 `.superpowers/sdd/2026-12-11-p006-test-baseline/task5-report.md`：
核心集合定义（文件 + 内容摘要）、main 裁决的实现方式与"无基线"处理、
白名单登记了哪些（含证据）、自测命令与结果、遗留问题。
返回：状态 / commit SHA / 一行验证摘要 / concerns。
