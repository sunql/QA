# P0-04 批次 2 — 任务清单（T01–T08）

**如实登记**：本批**只做了 T04 的公式分存子项**与 T05 的旧格式显式标注子项。
其余 T 项**未做**，原因逐条给出；**未做的不得计作已完成**。

| T | 状态 | 本批动作 / 复用 | 证据 |
|---|---|---|---|
| **T01 冻结样本** | **未做** | 未建立成对样本集（`pairs.csv`）。原因：真实 XLS/XLSX 对照样本需**脱敏业务文件**与人工定位真值，本批无该素材；且本批改动**不依赖**样本集即可自证（纯逻辑单测） | —（无） |
| **T02 核查配置** | **未做** | 未建立「上传/模板重分配/换版/重解析/重索引」状态矩阵。原因：仓内**不存在** `parseProfile` / `parse_profile` 解析配置实体（只读定位命中项为空，见 `verification.md` §1）⇒ 配置维度本身待与上游确认后再建矩阵 | —（无） |
| **T03 持久化与继承** | **未做** | 无配置实体可继承。**本包零迁移零 DDL**（`design.md` §3.2），故此项天然无落点；真要做需先有配置实体 | —（无） |
| **T04 表格恢复** | **部分完成（公式子项完成）** | ✅ 完成：公式**原式与缓存值分存**（`excel_cell_semantics.py`）；缓存三态 `PRESENT`/`MISSING`，**缺失不推算为零**；逐格带 `row`/`col` ⇒ **表头展开不改变原始定位**；`formulaSupport` 显式标注可读性。❌ **未做**：合并主格与**原坐标**保留、**展示格式**（数字格式）保留、原值保留 —— 既有 `_trimmedGrid`/`mergedRegions` 已覆盖前两项的**既有口径**，但「**展示格式**（number format）」仓内**未采集**，本包未加 | `verification.md` §3；`app/tests/unit/test_excel_cell_semantics.py`（8 例） |
| **T05 图像与旧格式** | **部分完成（仅可读性标注）** | ✅ 完成：`.xls`（BIFF8）⇒ `formulaSupport="UNAVAILABLE"`，**不冒充「这张表没有公式」**。❌ **未做**：原图字节提取与哈希校验、单点/双点/绝对锚点、隔离环境 XLS 转换与页签/图片数核对 | `verification.md` §3.3 |
| **T06 增量与恢复** | **未做** | 增量比对（工作表/区域/公式/样式/图片位置）与检查点机制未做。原因：需要 T03 的配置实体 + T05 的图片锚点作为比对基线 | —（无） |
| **T07 换版验证** | **未做** | 换版中断/恢复、差异解释、旧版追溯未做。⚠️ 原因：依赖 **P0-02 发布链真实跑通**（批次 1 已合入 `main`），但本包无真实 Milvus 集合与图片入库链路的联调环境 | —（无） |
| **T08 联调交付** | **未做** | `profile-matrix.csv` / `anchor-diff.csv` / 重试轨迹 / 旧版恢复记录**均未产出**。原因：T06/T07 未做 ⇒ 无数据可填（**不产空壳 CSV**） | —（无） |

## 变更文件

| 文件 | 改动 |
|---|---|
| `backend/app/services/excel_cell_semantics.py` | **新增**（364 行）：OOXML 直读取 `<f>` 原式 + `<v>` 缓存值；三态；共享公式继承 + `translated=False`；坏包降级空集合 |
| `backend/app/services/office_adapters.py` | **改**（+55/-8）：`_sheetBlocks` 增 `formulaCells`/`formulaSupport` 字段；`_blocksFromOpenpyxlWorkbook` 与 `_parseXlsxRawFallback` 两条路径都接 `collectFormulaSets` + `overlayMissingCacheFormulas`；`_parseXls` 显式标 `UNAVAILABLE` |
| `backend/app/tests/unit/test_excel_cell_semantics.py` | **新增**（208 行 / 8 例）：分存、三态、渲染口径、跨表、共享公式、坏包降级、按行分组 |

## 关联用例 ↔ 验收矩阵

| 验收矩阵 | 本批是否覆盖 | 用例 |
|---|---|---|
| C01 XLS 转换前后图片/页签数不符 | ❌ 未做（需转换环境） | — |
| C02 合并标题及隐藏页 | ❌ 未做 | — |
| **C03 缓存缺失的公式与实际零值 ⇒ 状态不同** | ✅ **覆盖** | `test_formula_with_cached_zero_differs_from_missing_cache`、`test_formula_without_cached_value_is_missing_not_zero` |
| C04 相同图片出现在两处 | ❌ 未做 | — |
| C05 插行/改名/图片移动 | ❌ 未做 | — |
| C06 换版中断重跑 | ❌ 未做 | — |
| C07 模板重分配后重索引 | ❌ 未做 | — |

⇒ **最小验收矩阵 7 行只覆盖 1 行（C03）**。其余 6 行为**未执行**，
**不因「本包通过」而视为通过**。

## 待办（交接给下一包 / 后续批次）

1. **T01 样本集**：需业务方提供脱敏 XLS/XLSX 成对样本 + 人工定位真值 ⇒ 才能出 `pairs.csv`。
2. **T02 配置矩阵**：仓内无解析配置实体 ⇒ 需先与上游确认「解析配置」落点，再建状态矩阵。
3. **T04 展示格式**：number format 未采集 ⇒ 需确认落点（`styles.xml` 的 `numFmt`）。
4. **T05 图片锚点 + XLS 转换**：需隔离转换环境（LibreOffice/xlrd）+ 原图哈希链。
5. **T06/T07**：需 T03 配置实体 + T05 图片锚点 + P0-02 发布链真实联调。
6. **T08**：`profile-matrix.csv` / `anchor-diff.csv` 在 T06/T07 完成后才可产出。
