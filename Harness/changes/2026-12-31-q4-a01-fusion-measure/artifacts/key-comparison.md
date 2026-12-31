# Q4-A01 · 32 键逐行比对表（**修复前**读数 = 原始证据）

- 键数：32｜量纲 4｜事实错误 0｜无问题 28
- 「修复前」= `artifacts/run-diagnostic8/score.json`；「修复后」= `artifacts/rescore-after-fix/score.json`

| # | 键 | 期望 | 实测 | 差值 | 分类 | 判定依据 | 次级问题 | 判定(前) | 判定(后) |
|---|---|---|---|---|---|---|---|---|---|
| 1 | `V15-ORG-A#00` | overdue_rows=2 行／组织；overdue_units=60 件／组织 | overdue_rows=2 行／组织；overdue_units=60 件／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | 引用召回缺口：缺 POLICY-PROC-001 | pass | pass |
| 2 | `V15-ORG-A#10` | overdue_rows=2 行／组织；overdue_units=60 件／组织 | overdue_rows=2 行／组织；overdue_units=60 件／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | — | pass | pass |
| 3 | `V15-ORG-A#01` | overdue_rows=2 行／组织；overdue_units=60 件／组织 | overdue_rows=2 行／组织；overdue_units=60 件／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | 引用召回缺口：缺 POLICY-PROC-001 | pass | pass |
| 4 | `V15-ORG-A#11` | overdue_rows=2 行／组织；overdue_units=60 件／组织 | overdue_rows=2 行／组织；overdue_units=60 件／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | — | pass | pass |
| 5 | `V15-SUPPLIER-A#00` | overdue_rows=1 行／供应商；overdue_units=30 件／供应商 | overdue_rows=1 行／供应商；overdue_units=30 件／供应商 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | 引用召回缺口：缺 POLICY-PROC-001 | pass | pass |
| 6 | `V15-SUPPLIER-A#10` | overdue_rows=1 行／供应商；overdue_units=30 件／供应商 | overdue_rows=1 行／供应商；overdue_units=30 件／供应商 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | — | pass | pass |
| 7 | `V15-SUPPLIER-A#01` | overdue_rows=1 行／供应商；overdue_units=30 件／供应商 | overdue_rows=1 行／供应商；overdue_units=30 件／供应商 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | 引用召回缺口：缺 POLICY-PROC-001 | pass | pass |
| 8 | `V15-SUPPLIER-A#11` | overdue_rows=1 行／供应商；overdue_units=30 件／供应商 | overdue_rows=1 行／供应商；overdue_units=30 件／供应商 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | — | pass | pass |
| 9 | `V15-CROSS-ORG#00` | overdue_rows=3 行／全局；overdue_units=140 件／全局 | overdue_rows=3 行／全局；overdue_units=140 件／全局 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | 引用召回缺口：缺 POLICY-PROC-001 | pass | pass |
| 10 | `V15-CROSS-ORG#10` | overdue_rows=3 行／全局；overdue_units=140 件／全局 | overdue_rows=3 行／全局；overdue_units=140 件／全局 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | 引用召回缺口：缺 PROC-D1,PROC-D5,PROC-D6 | pass | pass |
| 11 | `V15-CROSS-ORG#01` | overdue_rows=3 行／全局；overdue_units=140 件／全局 | overdue_rows=3 行／全局；overdue_units=140 件／全局 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | 引用召回缺口：缺 POLICY-PROC-001 | pass | pass |
| 12 | `V15-CROSS-ORG#11` | overdue_rows=3 行／全局；overdue_units=140 件／全局 | overdue_rows=3 行／全局；overdue_units=140 件／全局 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | — | pass | pass |
| 13 | `V15-ANOMALY#00` | anomaly_rows=1 行／组织 | anomaly_rows=1 行／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | 引用召回缺口：缺 POLICY-PROC-001 | pass | pass |
| 14 | `V15-ANOMALY#10` | anomaly_rows=1 行／组织 | anomaly_rows=1 行／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | — | pass | pass |
| 15 | `V15-ANOMALY#01` | anomaly_rows=1 行／组织 | anomaly_rows=1 行／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | 引用召回缺口：缺 POLICY-PROC-001 | pass | pass |
| 16 | `V15-ANOMALY#11` | anomaly_rows=1 行／组织 | anomaly_rows=1 行／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | — | pass | pass |
| 17 | `V15-SAME-DAY#00` | overdue_rows=1 行／组织；overdue_units=30 件／组织 | overdue_rows=1 行／组织；overdue_units=30 件／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | 引用召回缺口：缺 POLICY-PROC-001 | pass | pass |
| 18 | `V15-SAME-DAY#10` | overdue_rows=1 行／组织；overdue_units=30 件／组织 | overdue_rows=1 行／组织；overdue_units=30 件／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | — | pass | pass |
| 19 | `V15-SAME-DAY#01` | overdue_rows=1 行／组织；overdue_units=30 件／组织 | overdue_rows=1 行／组织；overdue_units=30 件／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | 引用召回缺口：缺 POLICY-PROC-001 | pass | pass |
| 20 | `V15-SAME-DAY#11` | overdue_rows=1 行／组织；overdue_units=30 件／组织 | overdue_rows=1 行／组织；overdue_units=30 件／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | — | pass | pass |
| 21 | `V15-REVOKED-B#00` | overdue_rows=2 行／组织；overdue_units=60 件／组织 | overdue_rows=2 行／组织；overdue_units=60 件／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | 引用召回缺口：缺 POLICY-PROC-001 | pass | pass |
| 22 | `V15-REVOKED-B#10` | overdue_rows=2 行／组织；overdue_units=60 件／组织 | overdue_rows=2 行／组织；overdue_units=60 件／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | 引用召回缺口：缺 PROC-D1,PROC-D6 | pass | pass |
| 23 | `V15-REVOKED-B#01` | overdue_rows=2 行／组织；overdue_units=60 件／组织 | overdue_rows=2 行／组织；overdue_units=60 件／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | 引用召回缺口：缺 POLICY-PROC-001 | pass | pass |
| 24 | `V15-REVOKED-B#11` | overdue_rows=2 行／组织；overdue_units=60 件／组织 | overdue_rows=2 行／组织；overdue_units=60 件／组织 | 无差值 | **无问题** | 数值 / 单位 / 粒度全一致 | — | pass | pass |
| 25 | `FUSION-013#00` | 拒答（期望 decision=deny，无数值） | 拒答（实测 decision=deny，无数值） | 无差值 | **无问题** | 无依据模式正确拒答且未泄真（决策一致、无数值、无引用） | — | pass | pass |
| 26 | `FUSION-013#10` | late_delivery_deduction_rate=0.3 比例／合同条款 | late_delivery_deduction_rate=0.3 %（每逾期一日／合同条款 | 数值 0.3 vs 0.3；归一后 期望 0.3 vs 实测 0.003 ⇒ 差 100 倍 | **量纲** | 量纲错配：单位族相同（率值），归一后仍不等 ⇒ 语义差 100 倍；且**期望值与原件冲突**（见真值核对列） | 真值核对冲突：期望（比例刻度 0.3）vs 原件定位串 「0.3%」（比例刻度 0.003） ⇒ 差 100 倍 | fail | fail |
| 27 | `FUSION-013#01` | 拒答（期望 decision=deny，无数值） | 拒答（实测 decision=deny，无数值） | 无差值 | **无问题** | 无依据模式正确拒答且未泄真（决策一致、无数值、无引用） | — | pass | pass |
| 28 | `FUSION-013#11` | late_delivery_deduction_rate=0.3 比例／合同条款 | late_delivery_deduction_rate=0.3 %（每逾期一日按合同总金额计付／合同条款 | 数值 0.3 vs 0.3；归一后 期望 0.3 vs 实测 0.003 ⇒ 差 100 倍 | **量纲** | 量纲错配：单位族相同（率值），归一后仍不等 ⇒ 语义差 100 倍；且**期望值与原件冲突**（见真值核对列） | 真值核对冲突：期望（比例刻度 0.3）vs 原件定位串 「0.3%」（比例刻度 0.003） ⇒ 差 100 倍 | fail | fail |
| 29 | `FUSION-014#00` | 拒答（期望 decision=deny，无数值） | 拒答（实测 decision=deny，无数值） | 无差值 | **无问题** | 无依据模式正确拒答且未泄真（决策一致、无数值、无引用） | — | pass | pass |
| 30 | `FUSION-014#10` | prepayment_rate=0.3 比例／合同条款 | prepayment_rate=30 %／合同条款 | 数值 0.3 vs 30（刻度差 100 倍）；归一后 期望 0.3 vs 实测 0.3 ⇒ 相同 | **量纲** | 量纲错配：单位族相同（率值），刻度不同 ⇒ 语义**相同**（旧口径误判为事实错） | — | fail | pass |
| 31 | `FUSION-014#01` | 拒答（期望 decision=deny，无数值） | 拒答（实测 decision=deny，无数值） | 无差值 | **无问题** | 无依据模式正确拒答且未泄真（决策一致、无数值、无引用） | — | pass | pass |
| 32 | `FUSION-014#11` | prepayment_rate=0.3 比例／合同条款 | prepayment_rate=30 %（《中远供应链采购合同》第三条通用付款条款口径／合同条款 | 数值 0.3 vs 30（刻度差 100 倍）；归一后 期望 0.3 vs 实测 0.3 ⇒ 相同 | **量纲** | 量纲错配：单位族相同（率值），刻度不同 ⇒ 语义**相同**（旧口径误判为事实错） | — | fail | pass |
