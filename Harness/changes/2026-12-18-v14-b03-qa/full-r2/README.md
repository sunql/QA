# B03-QA 新组合候选（post-rebase）冻结清单

- **分支**：`qa/v14-b03-final-r2`（本地评估，不推送、不合并）
- **候选 SHA**：`c0d73a13d51f0cb266ddf9d7e7d66593ed7dcb8e`
- **构成**：`origin/main` `12077da8` + `perf/v14-b03-pg-reset` `a94922a9` + `perf/v14-b03-wiki-delete` `17a587ef`（octopus merge，零冲突）
- **集成测试清单**：496 个文件，四分片 **124 / 124 / 124 / 124**
- **收集节点数**：1219 / 1244 / 1321 / 1094（合计 **4878**）
- **SHA256**：`manifest/sha256.txt`（18 项，全部校验通过）

## 下一轮运行

```bash
B03_QA_DIR=/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/Harness/changes/2026-12-18-v14-b03-qa/full-r2 \
  bash Harness/changes/2026-12-18-v14-b03-qa/full/run_full_shard.sh 1 A
```

顺序建议按任务书交错进行（例如 Round 1 ABCD → Round 2 DCBA → Round 3 BADC）。当前旧 `full/runs` 中的 `c3c7bd0e`（490 文件）数据为 pre-rebase 方向性证据，不能与本候选混算。
