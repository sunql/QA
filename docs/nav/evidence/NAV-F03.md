# NAV-F03 · 19 场景交互补验（Harness V1.3）

> 状态：**进行中（Draft）** ｜ 责任：D 线（A/C 接缺陷）｜ 日期：2027-01-02
> 任务书：`docs/1230/QA_NAV_F01-F08_Harness_V1.3/任务/NAV-F03_19场景交互补验.md`
> 基线：`origin/main` = `96dbb8e6`；本包只补证与提交交互测试，**不改产品**。
> 台账副本：`docs/nav/evidence/NAV-F03/F03交互38项.filled.csv`（不覆盖 `docs/1230` 原件）

## 1. 分类结论（复用 / 仅补证 / 确需代码修改 / 阻塞）

- 复用：授权登录与真实导航校验脚手架（`frontend/e2e/support/navUiReal.ts`）、D04 隔离栈配方（`Harness/changes/2027-01-01-q4-d04-full-site-regression/tools/`）、既有渲染截图（`docs/nav/ui/shots/q4-d04/`，仅作历史图证，**不替代交互验收**）。
- 仅补证：19 场景 × 2 视口交互实测 + 结果台账 + 反向授权读数。
- 确需代码修改：无（本包不改产品；失败缺陷只登记，交 A/C 线）。
- 阻塞：待 B 线 F06 权限矩阵裁定的争议/隐藏项；无筛选/无详情页的替代断言待签认。

## 2. 隔离环境

- 专用库：5434 `qa_metadata_test_navf03`（由 `qa_metadata_test_q4d04` 模板克隆，alembic 0235，125 菜单 / 22 隐藏 / 7 角色）。
- 端口：后端 `127.0.0.1:8074`、前端 `127.0.0.1:5224`；代码 = 本 worktree HEAD `96dbb8e6`。
- 开关：`ENABLE_NAV_CENTERS=true` 等同款开关、`AUTH_MODE=real`、`RATE_LIMIT_ENABLED=false`、向量同步关闭。
- 合成身份（均建在专用库，口令仅经环境变量/临时文件，不落仓库/证据/日志）：
  - `navf03_admin`（admin，合成管理员）
  - `navf03_business`（user + 业务叶授权）
  - `navf03_technical`（user + 技术叶授权）
  - `navf03_noauth`（user 无授权）

## 3. 执行与证据

- 独立交互 spec：`frontend/e2e/nav-f03-interaction.spec.ts` + `frontend/e2e/support/navF03.ts` + `frontend/e2e/nav-f03-interaction.playwright.config.ts`
- 结果台账：`docs/nav/evidence/NAV-F03/F03交互38项.filled.csv`
- 运行读数：`docs/nav/evidence/NAV-F03/run-results.json`
- 原始日志/退出码：`docs/nav/evidence/NAV-F03/run.log`、`docs/nav/evidence/NAV-F03/exit-code.txt`

## 4. 38 项结果

（待实测回填）

## 5. 失败与裁定

（待实测回填）

## 6. 待 F06 权限争议项

（待实测回填）

## 7. 剩余风险

（待实测回填）
