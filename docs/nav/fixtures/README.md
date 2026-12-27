# NAV-01 Fixtures（合成样本）

> **全部样本为 synthetic（合成）**：由 NAV-01 基线（`b63c7a93`）与 `menu-map.json` 元数据推导，**不含任何生产数据、真实用户、真实授权或收藏**；每个 JSON 顶层均有 `"_synthetic": true`。
> 契约定义见 [`../contract.md`](../contract.md) §4/§7/§8/§9。

## 正常响应最小样本（可直接给 A/C 并行 mock）

| 文件 | 场景 | 要点 |
|---|---|---|
| `navigation.business.json` | 业务视角最小响应 | `center.data` + `perspectives:["business"]`；仅业务组与叶；`utilities` 含 `item.home` |
| `navigation.technical.json` | 技术视角最小响应 | `center.data` + `perspectives:["technical"]`；含 `/data-quality` 与 `/ontology` 的 query 深链 `focusTarget`；不出现业务组/业务投影 |
| `navigation.procurement.json` | 采购工作区最小响应 | `center.app` 下 `group.app.procurement` 的叶全部 `placement:"workspace"`；不占全局二级导航 |
| `navigation.empty.json` | 空授权 | `centers:[]`、`utilities:[]`、`warnings:[]`；前端展示空态，**不得**回退全部菜单 |

字段口径：

- 顶层：`version:"nav-v1"`、`configVersion:"nav-config-v1"`、`centers`、`utilities`、`warnings`。
- 叶节点：`code / kind:"page" / labelKey / iconCode / sortOrder / path / placement / flag / presentationId / canonical / aliasOf / presentations[]`（`focusTarget` 可选）。
- `presentations` 每节点 1 条；多投影场景由同一 `code` 的多个节点（`canonical:false`, `aliasOf:<code>`）表达，见 `menu-map.json.projections`。
- 视角可用性按「有效叶的主视角」计算；投影不单独解锁视角。
- `labelKey` 在样本中使用 seed 当前 `label_key` / 展示文案；实际运行时以 DB 为准。

## 异常树样本（NAV-02 单测断言）

输入为合成 `menu_config` 行（`id/code/parent_id/path/visible/sort_order/label_key/icon_code`），`expected` 是归一化断言摘要（`centerCodes / leafCodes / omittedLeafCodes / warnings`），不要求逐字段比对完整响应。

| 文件 | 异常 | 预期 |
|---|---|---|
| `abnormal/cycle.json` | 分组互指成环 | 环节点+后代排除；健康叶 `item.ontology` 保留；warnings `CYCLE`/`CYCLE_DESCENDANT` |
| `abnormal/missing-parent.json` | 叶 `parent_id` 指向不存在节点 | 孤儿排除，**不提升**；warnings `MISSING_PARENT` |
| `abnormal/hidden-ancestor.json` | 分组 `visible=false`，子叶 `visible=true` | 子树排除且无 warning |
| `abnormal/duplicate-code.json` | 两行同 code | 全部该 code 行排除；其余健康叶保留；warnings `DUPLICATE_CODE` |

异常处理以 `contract.md` §8.2 为准：排除（fail-closed），健康分支照常返回（200 + `warnings`）。
