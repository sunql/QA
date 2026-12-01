# 批 2b-iii-b：Excel 作业指导书模板关联 + 图文关联 + 复核（2026-12-01）

分支 `feat/workinstruction-2biiib`（base `746a534b` → head `3be8d386`）。设计与计划：
`docs/superpowers/specs/2026-12-01-workinstruction-association-batch2biiib-design.md`、
`docs/superpowers/plans/2026-12-01-workinstruction-association-batch2biiib.md`。

## 落地

- 前置两修：Worker BIFF8 接线（.xls → sidecar `/convert-xls` → `converted_xls`；原件另存
  `media/orig/`）；`build_offline_images.py --profile parse-engine` 收编 sidecar。
- 迁移 0185：`workbook_template`（三版式种子 insert-if-absent）；0186：`workbook_issue`
  六码 CHECK（含 `UNKNOWN_TEMPLATE`）。
- Worker：`parseProfile=WORK_INSTRUCTION` 的 xlsx/xls 在网格/绘图落表后自动跑
  `runWorkbookAssociation`（真实入口 `runOnce`）；低置信/异常仍落 CANDIDATE + issue，不阻塞。
- 复核 API（`/documents/{id}/workbook/review`，双注册）：GET 密级 ACL；决策/重选 admin；
  CAS `expectedRevision`（`updated_time` 微秒）；确认链同事务同步 evidence。
- 前端独立复核页 `/documents/workbook-review/:catalogId`（brief Files 覆盖设计稿「抽屉」措辞），
  批量=前端循环逐行 CAS；终局行只读。
- 验收脚本 `backend/scripts/eval/sample_association_report.py`（真实 PG + MinIO + sidecar，
  `upload-async ⇒ runOnce ⇒ DB 断言`）。

## 验证证据

- 五样本金标准（金标准 001–005 全「实证」，extras 仅记录）：001 12 步/18 检验项/7 工序级图；
  002 图1–图6 step_photo=12 + 图5 称重 PARAM_CONFLICT；003 图6；004 图5 两行共存
  （evidence 141/150，同 step 216）；005 OP30=[45,46]/OP35=[47,48]、7 检验项、第 4 页
  DUPLICATE_PAGE、205/205 converted_xls。
- A5：`run-20261201T061314Z.json` → `passed=true`，hit@3=0.9877 / hit@5=1.0 / mrr=0.9839，
  85 用例 / 55 语料，无回退。
- 后端集成 4 文件 29 passed；真实 PG 迁移（0185/0186）9 passed；前端 21/21 + 全量 2872 + tsc 0；
  ruff 改动文件全绿。

## 部署要点

1. 迁移 0185/0186 先于镜像；`PARSE_ENGINE_URL` 语义不变。
2. sidecar 镜像必须含 `/convert-xls` 与 `/ocr-image`（本机 `qa-parse-engine:latest` 曾为旧构建，
   验收用 `:2biii`）。离线包由 `build_offline_images.py --profile parse-engine` 重新 build 后收编。
3. 复核页入口在文档列表行；无新菜单项（深链高亮落到 `/documents`）。

## 已知缺口（挂账）

- 模板选择不持久化：reassign 后 GET 重识别仍显示 UNKNOWN（数据已正确重生成）。
- 换版接口不收 `parseProfile`：改版文件不会自动关联（仅首传触发）。
- OCR/`convert-xls` 对全部 Excel 生效（非仅 WORK_INSTRUCTION），逐媒体顺序有墙钟成本。
- 复核页右列为关系候选（无工步/检验项数据源）；左列无缩略图（无媒体下载路由）。
- `auxiliary` 变更履历与 `picture_note` 未落表；多 table 同 sheet 时 `gridMeta` 按表名键合并。
- worker 905 行（+12 调用点，超 893 基线，终审豁免）。
