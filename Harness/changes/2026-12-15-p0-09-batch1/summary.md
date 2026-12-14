# P0-09 联合验收与剩余整改 — V1.2 批次汇总

## 工作包信息

```
工作包  P0-09 联合验收与剩余整改（派单序号 06/09，V1.2 增量）
基线    main 8a8ab85e（#197/#198 已并）+ P1-03 V1.2（e6deaec8）
分支    feat/p0-09-joint-recheck（自 feat/p1-03-evidence-batch1 拉出；未 push）
结论    J02/J05/J06/X01/X02 闭合；J03 由 P1-03 V1.2 解除阻塞；生产条件仍未闭合
```

## 实际改动文件

| 文件 | 改动 |
|---|---|
| `backend/app/services/session_fork_service.py` | 复制前逐条可见性过滤（不可见 ⇒ 中性占位 + 清空 SQL/图/引用/计划/步骤/trace）；全部不可见 ⇒ 受控无结果；副本写入 + 归属登记同事务 |
| `backend/app/services/session_ownership_service.py` | 新增 `claimSessionOwnershipInSession`（同并发语义、不自行 commit） |
| `backend/app/services/export_delivery_recheck.py`（新） | 交付前用本次交付**实际依赖的资产**逐个复核（asset 完整键 / legacy 裸名 / 解析不出 fail-closed） |
| `backend/app/api/v1/session.py` | 导出路由 build 后、交付前调用复核；fork 路由传 `user=_user` |
| `backend/app/tests/integration/test_p0_09_batch1_recheck.py`（新） | 5 条验收（复制可见性 ×2、复制原子性、并发隔离、PDF 交付前复核） |

无迁移、无数据写入、无接口契约变化。

## 未重写的现有能力（复用）

四入口可见性统一求值器、导出 payload 可见集合与占位、敏感交付复核与两段式台账、
复制口径比读更严的守卫、公共示例脱敏与管理员审计、P1-03 逐步依赖快照。

## 测试结果

| 集合 | 结果 |
|---|---|
| P0-09 既有四套件 + 本批新套件 | **72 passed**（exit 0） |
| 关联回归（P0-08 C05 / P0-07 验收 / export_pdf / P1-03 契约 + 单测） | **44 passed**（exit 0） |
| RED 复跑（还原服务文件，仅留新测试） | 4 failed / 1 passed（修复前） |
| `ruff check`（改动文件） | All checks passed |
| `git diff --check` | exit 0 |

## 专项交付物

| 文件 | 内容 |
|---|---|
| `J01-J08.csv` | J01–J08 + X01–X03 逐项节点与实测 |
| `fork-atomicity.md` | 复制可见性过滤与同事务原子性（RED 证据 + 修复口径） |
| `pdf-recheck.md` | PDF 交付前复核（窗口内撤权不交付字节） |
| `G1-checklist.md` | V1.2 增量 G1 清单：J03 阻塞解除、生产条件仍未知不写零、待拍板项 |

## 待决（需签署人拍板）

1. **J07「显式正文授权」是否做成治理审批面**：仓库 RBAC 仅 `admin`；建议独立角色方案
   （另包），本批不新造第二套角色。
2. **J08「旧消息缺依赖」处置口径**：当前 = `policy_status=unknown`（不可证）+ 可见性沿用
   资产级；若要求「缺依赖一律隔离」，需另开变更（影响面 = 全部存量回答）。
3. **生产条件四项**（调度身份 pending 数、资产歧义清单、凭据轮换、灰度与多副本观测）
   **本包未执行**，未知不写零。
4. **T07 同 SHA 三轮**：须在最终候选冻结后由 P0-06 跑，本包不拼接旧 SHA。
5. **核心测试集合纳入**：门禁文件仅 P0-06 维护。
