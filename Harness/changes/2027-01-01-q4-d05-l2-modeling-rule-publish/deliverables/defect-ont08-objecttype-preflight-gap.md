# 产品缺陷登记 ｜ ONT-08 候选 objectType 预检放行、草稿发布阶段 422

**发现于**：Q4-D05 · L2.04 第11行实测 ｜ **日期**：2027-01-01
**环境**：5434 / `qa_metadata_test_q4d05`（ASGI 完整 API 链路 + 真实 PG）

## 1　现象（已复现）

1. 真实 v4 建模（run#5，deepseek-chat，prompt `ont08-modeling-v4`）产出 OBJECT 候选
   #34 `class:PurchaseOrder`，`payload.objectType = "ENTITY"`；
2. 管理员对 #34 普通接受 → **200**，生成草稿 `ont08-34`（CLASS CREATE）；
3. `POST /api/v1/knowledge-drafts/ont08-34/approve` → **200**（`APPROVED`，绑定 candidateDigest
   `bde0d404888386aacb64d8d856bccaa46cc8ca3385ee80178cb6cdcff30317a8`）；
4. `POST /api/v1/knowledge-drafts/ont08-34/publish {"version":"v2027-d05-11"}` → **422**：
   `候选快照不合法：Manifest 不满足契约：classes[37].objectType：'ENTITY' is not one of
   ['Master', 'Transaction', 'Reference', 'Event', None]`
   （草稿项回到 APPROVED，`semantic_release` 未新增，ACTIVE 仍为 1）。

**复现命令**（工具已入库）：
`backend/.venv/bin/python Harness/changes/2027-01-01-q4-d05-l2-modeling-rule-publish/tools/run_l2_04_publish_11.py`
→ 日志 `logs/run_l2_04_publish_11.log`；证据 `evidence/l2_04_publish_draft.json`。

## 2　影响范围

- **所有由 ONT-08 真实建模产出的 OBJECT 候选**的载荷 `objectType` 都是模型域取值，不是 manifest 契约枚举：
  - 本包真实 v4 产出：#17-#21、#30-#35 → `ENTITY` / `DIMENSION`；
  - 克隆自 5433 的 prompt-v2 真实候选：#1-#12 → `ADS_FACT` / `DIM` / `BIZ_HEADER` / `BIZ_LINE`。
  - 即：**候选→草稿→审批全链路放行，到发布（切换权威快照）才 422**，且第一次接触该错误是在
    发布动作上（预检/审批都没有提前拦）。
- 违反仓内既有设计口径「预检放行、发布拦下 ⇒ 用户填完才炸」（`ai_application_rule_guard.py` 注释同源原则）。
- 不涉及数据损坏：发布 422 为事务前校验，草稿保持 `APPROVED` 可修正（本轮以真实候选 #35 在审阅阶段把
  `objectType` 修改为 `Transaction` 后发布成功，见 L2.04 #11 证据 `l2_04_publish_draft_b.json`）。

## 3　定性

- **产品缺陷（契约口径不一致）**：`draft_manifest.ALLOWED_CLASS_FIELDS` 允许 `objectType` 任意字符串；
  `draft_preflight`（CLASS CREATE/UPDATE）未做 manifest 契约枚举校验；`modeling_prompt.ALLOWED_PAYLOAD_KEYS`
  对 OBJECT 的 `objectType` 无枚举约束；`manifest` 契约校验只发生在 `validateManifest`（发布时）。
- **不是** D05 测试数据问题（真实模型 + 真实候选路径触发）。

## 4　责任角色

| 角色 | 职责 |
|---|---|
| **C1**（INT-02 草稿契约 / draft_preflight / manifest 校验） | 在**预检**阶段（`draft_preflight` CLASS payload）校验 `objectType ∈ {Master,Transaction,Reference,Event}`（或与 manifest 同源枚举）；让候选接受/草稿预检提前 422，而不是发布才 422 |
| **C4**（ONT-08 建模候选白名单） | 在 `ALLOWED_PAYLOAD_KEYS`/`modeling_prompt` 给 `objectType` 明确枚举（并回填到 prompt v5 或同版校验） |
| **B2 / 联验** | 补「真实候选 publish」回归用例；`ont08 → draft → publish` 端到端纳入联验 |

## 5　本包处置

- 按 D05 纪律：**只登记、未修改产品代码**（缺陷不在本包授权范围；最小修复需改动 C1/C4 共享契约与提示版本）。
- L2.04 #11 用真实候选 #35「审阅阶段修改 objectType → Transaction」后完成全链路实测（不改产品）。
- 证据：`evidence/l2_04_publish_draft.json`（422 原样）、`evidence/l2_04_publish_draft_b.json`（修正后 200）。
