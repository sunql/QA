# 生产只读核对步骤（D01.03 —— 不得在生产执行写操作）

> 生产启用任务缺执行身份的真实数量**未知**；本包**不**给出任何生产数字，
> 也**不得**把「未核对」写成 0。

1. 只读盘点（维护窗口 / 生产恢复副本 / 只读副本）：

   DATABASE_URL=<生产只读连接> \
   python -m scripts.v14_d01_identity_inventory inventory \
     --evidence-dir evidence/prod-identity

2. 只读补录预演（不写）：

   DATABASE_URL=<生产只读连接> \
   python -m scripts.p0_01_schedule_identity_audit plan --output evidence/prod-schedule-plan.json

3. 资产歧义核对（只读）：

   DATABASE_URL=<生产只读连接> \
   python -m scripts.p0_01_asset_key_backfill dry-run --output evidence/prod-asset-dry-run.json

4. 判据：
   - `reconciliation.activePending`（= null_identity + invalid_user）**必须为 0**
     才可建议开放；
   - `sourceConflict` 必须由责任人逐条确认（不得自动补录）；
   - `assetAmbiguity.byResolution` 的 `zero_match` / `multi_match` 必须清零
     或转人工认领；
   - 以上任一项**未取得可信证据** ⇒ 结论写「未核对」，不写 0，不放行。

5. 补录写操作（``p0_01_schedule_identity_audit apply``）需**单独审批 + 备份**，
   不在 D01 范围。

