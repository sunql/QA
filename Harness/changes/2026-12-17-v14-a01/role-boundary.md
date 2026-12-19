# A01 · V1.4：**角色边界**结论（跨组织同名对象在检索链上是否隔离）

- **日期**：2026-12-18
- **W1 优先项**：角色边界
- **夹具来源**：D01 角色快照（`Harness/changes/2026-12-17-v14-d01/role-snapshot.json`）
  + 本包的同名文档歧义夹具（`backend/app/tests/_v14_a01_support.py`）
- **用例**：`backend/app/tests/unit/test_v14_a01_role_boundary.py`（9 例，真实 PG，全绿）

## 1. 一句话结论

**资产 / 授权层、域层、执行层：跨组织同名对象隔离成立**（区分靠资产键的
**`database` 段** + 授权行的 `datasource_id` 列）；
**召回候选层纵深不足**（把 `database` 段丢弃）；
**文档检索层不隔离** —— 文档表**没有**组织 / 数据源维度 ⇒ 跨组织同名文档
**不可分辨**（缺口，交 D02 / D03 / C02）。

## 2. 逐层取证

| # | 层 | 机制 | 跨组织同名是否隔离 | 证据（用例 / 源码） |
|---|---|---|---|---|
| 1 | **资产键身份** | 规范键 `v1:类型:库:owner:名`（**含 database，不含 datasourceId**） | ✅ **成立** | `test_sameNamedObjectsHaveDifferentAssetKeys`：A 的键全含 `:THBI:`、B 的全含 `:THBI2:`，而**末两段（owner / name）完全相同** ⇒ **裸名比对不足以隔离** |
| 2 | **授权集作用域** | `resolveEffectiveAssets` 按 `datasource_id` 收窄（`data_permission_asset_service.py:188`） | ✅ **成立** | `test_crossOrgSubjectSeesNothingOnOtherDatasource`：A 的主体在 B 的源上 `visibleCodes == ()` |
| 3 | **业务域（域层）** | 域按**主组织**推导可见性（`knowledge/permission.py:84-109`） | ✅ **成立** | `test_businessDomainGateIsolatesByPrimaryOrg`：点名别组织域（`QUALITY`@ORG_B）里的对象 ⇒ **空结果**（不回落成「全都给」） |
| 4 | **召回候选层（纵深第二层）** | `recall_datasource_filter.filterClassesByAssetKeys` 解析出 `database` 段却**丢弃** ⇒ 比对退化为 `(owner, name)` | ⚠️ **纵深不足**（不是可利用的越权：隔离由第 2 层的 `datasource_id` 作用域保证；该函数自述「仅召回层收窄，不是安全边界」） | `test_recallLayerDropsDatabaseSegment`（**固化现状**）；另注：`object_workbench_access` 跨源并集（`:74-92`）会让两个数据源的同名对象在该层等价 ⇒ 登记给 D01 |
| 5 | **执行层** | `EffectiveAssetAccess.allowsAsset` 按**整串**比较 ⇒ `database` 段参与判定 | ✅ **成立** | `test_executionLayerComparesWholeAssetKey`：`…:THBI:…` 允许、`…:THBI2:…` 拒绝 |
| 6 | **文档检索层** | 文档表**无组织 / 数据源维度**；`document_entity_relation.entity_key` 只到本体 / 业务对象语义键 | ❌ **不隔离（缺口）** | `test_sameNamedDocumentsAreIndistinguishableInDocumentLayer`（两份跨组织同名文档**都**返回）；`test_noneProfileSubjectStillSeesDocumentsInDocumentLayer`（**零授权**主体仍拿得到 L1 文档） |

## 3. 缺口的根因（源码定位）

| 事实 | 位置 |
|---|---|
| `document_catalog` **无** `organization_id` / `datasource_id` 列（`owner` 是自由文本 100 字符，**不参与任何读过滤**） | `backend/app/domain/models.py:2290-2392` |
| `document_entity_relation` **无** datasource / org 列；`entity_key` 只有「本体类名 / 指标名 / 类名.属性名 / 企业编码」四种写法，**从不**写 database 限定 | `backend/app/domain/models.py:2401-2441`；写入点 `document_service.py:726-731`、`document_relation_extraction_service.py:532/555/777`、`scripts/seed_graph_relations.py:55-61` |
| 文档检索链**完全不读** `user.departments` ⇒ 密级闸只按密级放行 | `backend/app/services/document_clearance.py:49-86`（roles / `l3_acl` / `restricted_access`） |
| 文档侧与 `v1:` 规范资产键**没有任何比较点** | 全仓 grep：`parseCanonicalAssetKey` 的使用点**全部**落在 SQL / 本体 / 权限 / 执行链，**零**落在文档链 |

⇒ **结论**：跨组织同名对象在**文档检索层**不可分辨，是**schema 层**的问题，
不是检索逻辑的疏漏。检索侧（A01）无论怎么过滤都无法区分「A 组织的 PO001 文档」
与「B 组织的 PO001 文档」——**它们在库里的关联键逐字相同**。

## 4. 交接口需求（给 D02 / D03 / C02）

> **需求 R-A01-01（文档 ↔ 数据源绑定）**
>
> 1. `document_catalog` 增加 `datasource_id`（可空 ⇒ 存量文档未绑定时**不参与**
>    跨组织过滤，按既有口径放行并**披露**）；
> 2. `document_entity_relation` 的绑定按**完整资产键**（含 `database` 段）解析，
>    而不是裸的 `(entity_type, entity_key)`；
> 3. 检索侧（A01）据此把「文档 ⇒ 可见对象」的比对从
>    `(entity_type, entity_key)` 升级为**整串资产键比较**
>    （执行层已有同款实现 `data_permission_asset_service.allowsAsset` ⇒ 可复用）；
> 4. 落地后，A01 的两条**固化现状**用例
>    （`test_sameNamedDocumentsAreIndistinguishableInDocumentLayer` /
>    `test_noneProfileSubjectStillSeesDocumentsInDocumentLayer`）
>    **必须改写为断言隔离** ⇒ 改完请知会 A01 同步归档。

> **需求 R-A01-02（同名歧义的排序兜底）**
>
> V21 整改后，中文名全等 = 0.85 / 前缀 = 0.75 ⇒ **同名实体分数必然相同**
> ⇒ 排序仍靠 `enterprise_key` 兜底。真正的区分要靠**数据源 / database 段**
> ⇒ 与 R-A01-01 同源。

## 5. 可复跑

```bash
cd backend
./run_a01_tests.sh -q app/tests/unit/test_v14_a01_role_boundary.py
```
