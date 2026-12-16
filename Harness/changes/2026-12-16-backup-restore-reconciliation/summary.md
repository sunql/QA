# 实际备份恢复 + 业务数量与索引指针对账（V1.3 §3 P0-06 行）

计划依据：`docs/1211/1214/QA_Development_Plan_V1.3.md` §3「P0-06 测试发布」行
⇒「复用 flush 定位结论，验证超时隔离，核独立门禁裁决及**真实备份恢复**」；
§1 已有进展表 ⇒「复用迁移结果，**补实际备份恢复、业务数量和索引指针对账**」。

## 1. 为什么补这个

此前只验过 **alembic 版本**（0205 → 0216 连续升级 + 0216→0215→0216 往返可逆），
但「版本对得上」≠「数据对得上」⇒ G1 的「迁移恢复」证据不完整。

## 2. 交付

`scripts/verify_backup_restore.sh`（本地开发库专用）三段：

1. **实际备份**：`pg_dump` 真实 dump 文件（并检查体积 ⇒ 空备份不算数）；
2. **实际恢复**：重建空库 `qa_metadata_test_restore` ⇒ `psql` 恢复 ⇒ 核对 `alembic_version`；
3. **对账**：
   - **业务数量**：25 张关键表逐表行数比对（本体 / 菜单 / 授权 / 会话 / 文档 / 索引指针 / 组织用户…）；
   - **索引/版本指针内容**：6 组逐行校验和（`document_index_run` / `document_version` /
     `semantic_release` / `session_query_state` / `ontology_class` / `organizations`）
     ⇒ 不只看行数，**内容**也要一致。

## 3. 本地实测结果（2026-12-16，源库 = 本地 qa_metadata，版本 0216）

| 项 | 结果 |
|---|---|
| 备份 | 143,722,329 字节（真实 dump） |
| 恢复 | 成功 |
| alembic 版本 | 源 0216 = 恢复 0216 ✅ |
| 业务表行数（25 张） | **全部一致** ✅（例：ontology_class 81、ontology_property 4216、session_message 1790、document_index_run 131、menu_config 83、permission_grant 96） |
| 索引/版本指针校验和（6 组） | **全部一致** ✅ |
| 脚本退出码 | 0（有任何差异 ⇒ 非 0） |

## 4. 边界

- ⚠️ 只覆盖**本地开发库**；生产恢复演练按发版流程（thdeploy §7 回滚）另做。
- ⚠️ Milvus 侧的向量不在 PG 备份里 ⇒ 本对账覆盖「PG 侧索引指针」，向量本体的一致性
  属 P0-02 索引服务的范围。
