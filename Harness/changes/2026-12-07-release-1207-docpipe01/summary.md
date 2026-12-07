# 变更：2026-12-07-release-1207-docpipe01

- **日期**：2026-12-07（方案产出；执行日期待定）
- **标识**：`1207-docpipe01`（贯穿镜像 tag / pre- 锚 tag / pg_pre_ 备份名 / 本目录）
- **状态**：**ready-to-deploy**（2026-12-07 三镜像已构建 + 自检通过；待生产上机执行，Phase 0 起步）

## 发版内容（一句话）

生产端自 1128（`main @ d89f058d`、迁移 0174）一次性追平至 `main @ 15376bab`（321 commits）：
文档管线全量（批 0–5d：异步上传/格式引擎/版本化向量/图谱多模态/多证据/产物清单/运行看板/页内高亮+REGRAPH）
+ 生效时间闸 + 历史引用锚定；**新增 document-worker 与 parse-engine 两个生产容器**；
**v1 Milvus 集合下线作为门控 Phase 6**（五门槛全满足才 drop）。

## 关键决策

| 决策 | 内容 |
|---|---|
| PRE_VER | `0174`（用户 2026-12-07 实测确认） |
| 迁移区间 | 0174 → 0198（24 条，全有 downgrade；含存量回填 ⇒ pg_dump 必做） |
| 检索底座 | 本次发版保持 **v1**（红线）；v2 切换 = 门控 Phase 5（存量旧文档无 parse_run ⇒ 回填候选 0，须先补解析） |
| v1 下线 | 用户裁决时机 = 本发版窗口**决策**；执行条件 = 五门槛（v2 稳定 24h / 看板无 error / 不再回退 / 计数对齐 / 存量清零） |
| 显式预迁移 | 必须（新 ORM 读新列；1128 模式沿用） |
| 回滚代价 | downgrade 0174 会 drop 新表 ⇒ 窗口内新上传文档丢失；pg_dump 为恢复源 |

## 执行记录（上机后回填）

- [ ] Phase 0 预检结果：
- [ ] Phase 1 锚点（pre tag / pg_dump 文件名 / PRE_VER）：
- [ ] Phase 2 镜像 sha256：
- [ ] Phase 3 预迁移耗时与 Running upgrade 条数：
- [ ] Phase 4 验收探针结果：
- [ ] Phase 5/6 执行日期与门槛核对：

## 交付脚本（`scripts/`，生产 /tmp/release-1207-scripts/）

**口径（用户裁决 2026-12-07）：只把「手工编辑类」步骤脚本化，其余全部手工逐步执行。**

| 脚本 | 对应 Phase | 说明 |
|---|---|---|
| `merge_compose_1207_docpipe01.sh` | Phase 3.1 | compose 合入 document-worker/parse-engine 两段（awk 插入 + config 校验 + 失败还原备份；幂等） |
| `append_env_1207_docpipe01.sh` | Phase 3.2 | .env 备份后幂等追加两键 + DOCUMENT_VECTOR_COLLECTION 守卫（只追加不改既有行） |

Phase 0/1/2 与 3.3 起（预检/锚点/传输加载/预迁移/容器切换）均为 runbook 里的手工粘贴命令。

## 关联

- runbook：`runbook.md`（本目录，SSOT）
- 上次发版：`Harness/changes/2026-11-28-release-1128-numbering/`
