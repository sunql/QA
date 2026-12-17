# B05 三轮产物清单（V1.4 · 首日建立）

总控指令：「开工首日同步建立 …B05 的三轮产物清单」。

## 已有同版有效证据（不重跑）

- **候选 SHA `29e189eb`** / run `50034312600` / 三轮全 success、失败 0/0/0
- 归档：`Harness/changes/2026-12-17-v13-three-round-g1/`（18 个产物文件 + summary）
- 偏斜数据：+16.1% / +59.1% / +48.1%（integration），shard 1 连续两轮垫底 70 分 ⇒ 结构性偏重
- 采集能力：`backend/ci_phase_times.py`（默认 no-op）+ `qa_perf_ops.py` + `summarize_integration.py`（#237 已合入）
- **B05 的归因工作从这批数据开始**；「最终 SHA 变化才按新候选重新取证，已有同版有效证据不重跑」（总控 §1）
