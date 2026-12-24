# ONT-08 回退

## 回退项

| 层 | 回退动作 | 数据影响 |
|---|---|---|
| 开关 | `ENABLE_ONTOLOGY_MODELING=false` ⇒ 整组 `/api/v1/ontology-modeling/*` 不注册（404） | **无**（候选数据留在库里） |
| 迁移 | `alembic downgrade 0229` | ⚠️ **删三张表 ⇒ 候选与人工决定一并消失** ⇒ **回退前必须先导出** |
| 前端 | 回滚前端镜像 | 无 |
| 配置 | 删 `ENABLE_ONTOLOGY_MODELING` 行（`.env`） | 无 |

## 降级前的硬闸（迁移自带）

`modeling_candidate` 非空时 `downgrade` **抛 RuntimeError 并中止**（退出码 1），
错误信息含**导出指引**（先导出 `modeling_candidate` 与 `modeling_candidate_event` 并人工确认后清空表，再重跑）。
⇒ **不静默删数据**。

## 恢复步骤

1. 关 `ENABLE_ONTOLOGY_MODELING`；
2. 导出候选与事件（`select * from modeling_candidate` / `modeling_candidate_event`）；
3. 人工确认后清空两表 ⇒ `alembic downgrade 0229`（此时才允许）；
4. 需要回滚代码时按发版方案的 `pre-` 锚点换镜像（三个消费者：backend / agent-orchestration-worker / document-worker 一并 recreate）。

## 异常处置

| 现象 | 处置 |
|---|---|
| `alembic heads` 出现两个 head | ⛔ 停手：检查 0230 的 `down_revision` 是否为 0229（**不是** 0227/0228） |
| 候选重复（同 scope+type+target 两条） | 唯一约束应阻止 ⇒ 查是否绕过了 ORM 直接写库 |
| 草稿未生成（接受后） | 查 `ENABLE_KNOWLEDGE_DRAFT` 是否开（INT-02 默认关 ⇒ **草稿层未启用 ⇒ 409**） |
