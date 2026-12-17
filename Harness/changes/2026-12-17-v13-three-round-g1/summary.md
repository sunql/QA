# 同版三轮（G1 代码维度证据）· 归档

- **候选 SHA**：`29e189eb`（run 50034312600，同一 run 的三次 attempt）
- **驱动**：`bash scripts/three_round_regression.sh 50034312600 /tmp/three_rounds_g1`（exit 0）
- **三轮结论**：全 success、失败 0/0/0、headSha 逐字节一致、attempt 严格递增 1<2<3
- **核心检查独立核对**：`check_core_test_set.py --run 50034312600` ⇒ OK（51 核心集成套件 0 缺失）
- **独立门禁**：轮 2 `merge-gate/failure-set-dict=failure` 为 main push run 的预期口径，单列披露，不计入 pytest 失败集合

## 三轮耗时与偏斜（T03/T05 输入）

| 轮 | integration 均值 | 最慢片 | 偏斜率 |
|---|---:|---|---:|
| 1 | 48.2 分 | shard 0（56 分） | +16.1% |
| 2 | 44.0 分 | **shard 1（70 分）** | +59.1% |
| 3 | 47.2 分 | **shard 1（70 分）** | +48.1% |

shard 1 连续两轮垫底 70 分（轮 1 仅 44 分）⇒ 结构性偏重 + 随机波动并存；
T05 历史加权分片走「先离线模拟 → 独立诊断任务 → 单独评审」，未切。
