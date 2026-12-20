# 提交绑定样例（T03 / C06）

接口：`PUT /api/v1/ontology-actions/bindings`（admin-only；`ENABLE_ONTOLOGY_ACTIONS=true` 且隔离沙箱环境）。

## 1. 合法保存请求（绑定动作 SIM_REGISTER v1 到 SIM_ITEM）

```json
{
  "objectCode": "SIM_ITEM",
  "kind": "ACTION",
  "capabilityName": "SIM_REGISTER",
  "capabilityVersion": 1,
  "allowedRoles": ["ONT05_OPERATOR"],
  "enabled": true,
  "expectedRevision": 1
}
```

响应（示例，200）：

```json
{
  "id": 3,
  "objectCode": "SIM_ITEM",
  "kind": "ACTION",
  "capabilityName": "SIM_REGISTER",
  "capabilityId": 3,
  "capabilityVersion": 1,
  "capabilityStatus": "ENABLED",
  "disabledReason": null,
  "allowedRoles": ["ONT05_OPERATOR"],
  "enabled": true,
  "effectiveAvailable": true,
  "revision": 2,
  "updatedBy": "ont05_admin",
  "updatedTime": "2026-12-20T00:00:00Z"
}
```

> 种子绑定的初始 `revision=1`；保存成功 `revision+1`。完整实际清单/禁用样例见 `binding-samples.json` 与
> `evidence-capture.json`（隔离库实跑）。

## 2. 拒绝样例（均已由 C06 / T03 用例实测）

| 输入 | 响应 | 原因码 / 说明 |
|---|---|---|
| `capabilityName: "UNKNOWN_FN"` | 422 | `CAPABILITY_NOT_REGISTERED`（只能绑定已注册能力） |
| 注册能力 `handlerRef: "__import__('os').system('id')"` | 422 | `DYNAMIC_IMPORT_FORBIDDEN` |
| 注册能力 `handlerRef: "https://evil.example/run"` | 422 | `URL_FORBIDDEN` |
| `allowedRoles: ["<script>alert(1)</script>"]` | 422 | `SCRIPT_FORBIDDEN` |
| `expectedRevision: 99`（当前 1） | 409 | `REVISION_CONFLICT` + `currentRevision=1`，原绑定保持 revision=1 |
| 非 admin 调用 | 403 | `requireAdmin` |
| 绑定已禁用能力 | 409 | `CAPABILITY_DISABLED` |

## 3. 输入限制（服务端强制）

- 能力类别仅 `RULE / FUNCTION / ACTION`；能力名 `^[A-Z][A-Z0-9_]{1,63}$`；
- handler 仅白名单：`rule_positive_open` / `fn_available_qty` / `action_sim_register`；
- `paramsSchema` 仅允许 `allowedFields / required / types`（number|string|boolean）`/ maxLength / defaults / units`；
- 角色 ≤20、`^[A-Za-z0-9_:-]{1,64}$`；任何字段递归拒绝 `<script` / `javascript:` / `http(s)://` / `__import__` / `eval(` / `exec(` / `import(` 等；
- 禁用能力保留在清单中（`status=DISABLED` + `disabledReason`，`effectiveAvailable=false`），历史可追溯但不进入可选列表。
