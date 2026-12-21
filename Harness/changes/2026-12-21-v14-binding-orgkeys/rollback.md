# rollback · 绑定补组织/状态键

- **本包无迁移、无配置项、无开关** ⇒ 回退 = **revert 代码**（`git revert` 或 squash-merge 的逆向）。
- 回退后：候选名单回到 `ORG_CODE`/`UNIT` 开头（生产 `COM_CODE`/`PO_UOM` 不再被识别）⇒ 需生产绑定自带
  `ORG_CODE`/`UNIT` 才不 fail-closed；否则回到「缺单位 ⇒ 422」的上包状态。
- 原因码不遮蔽能力（`details.missing`）随本包回退消失 ⇒ 回到「一次只报一个缺口」。
