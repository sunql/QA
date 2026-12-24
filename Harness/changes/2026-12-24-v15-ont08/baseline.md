# ONT-08 基线复用表

## 复用（未重造）

| 能力 | 位置 | 说明 |
|---|---|---|
| 本体候选审核机制 | `app/api/v1/ontology_discovery.py` + 既有审核流 | ONT-08 只补「本体建模候选」这一来源，复用审核骨架 |
| 单位及术语候选审核 | 迁移 0224 + `term_dictionary_service`（#272 缺口修复线 2） | **沿用既有审核机制**，不新建 |
| 草稿单一写入口 | `app/services/knowledge/draft_change_service.py` / `draft_manifest.py` | INT-02（迁移 0226）⇒ 人工接受**只生成草稿** |
| 统一对象标识 | `app/services/ontology_object_key.py`（ONT-07 #298） | `class:` / `property:` / `term:` / `relation:` 前缀**同源** |
| 关联有效期口径 | `app/services/knowledge/relation_validity.py`（#274/#275） | 唯一口径，不复制 |
| 模型网关 / 受控数据名单 | `app/infrastructure/llm/` | 复用现成客户端与名单闸 |
| 脱敏 | `app/services/ontology_modeling/modeling_redaction.py`（本包新增，参照 OPS-02 的统一脱敏实现） | **只存必要标识** |
| 效果基线口径 | `modeling_evaluation.py` + `modeling_truth.py` | 数字**可复算**（集合交/差） |

## 新增

| 文件 | 行 | 说明 |
|---|---|---|
| `app/domain/ontology_modeling_models.py` | 302 | 3 张表 ORM |
| `alembic/versions/0230_v15_ont08_modeling_candidates.py` | 314 | 迁移 0230 |
| `app/services/ontology_modeling/*.py` | 2644 | 7 模块（见 summary） |
| `app/api/v1/ontology_modeling.py` | 342 | 10 个端点 |
| `app/schemas/ontology_modeling.py` | 239 | 请求/响应契约 |
| `app/tests/unit/test_v15_ont08_modeling.py` | 360 | 14 例 |
| `app/tests/integration/test_v15_ont08_modeling.py` | — | 16 例 |

## 差异与新增面

| 面 | 说明 |
|---|---|
| 新表 | `modeling_run` / `modeling_candidate` / `modeling_candidate_event` |
| 新端点 | `/api/v1/ontology-modeling/*`（10 条） |
| 新开关 | `ENABLE_ONTOLOGY_MODELING`（**默认关**）⇒ 关闭时整组不注册 |
| 新守卫登记 | `test_feature_flags_two_state._ROUTE_GATES` + `test_governance_write_route_auth` |
| CI 基线 | 新增 1 个 integration 文件 ⇒ **需重算**（本包未改 `baseline.csv`） |
