# C6 请求与响应样例（隔离沙箱）

本文件由 `capture_ont05_evidence.py` 在隔离测试库（`qa_metadata_test_v14ont05`）
+ 完整 HTTP API 链路实跑生成；原始输出见 `evidence-capture.json`。

## 1. 试算成功（A 操作员 · X-01 权威值 3）
请求：
```json
{
  "objectCode": "SIM_ITEM",
  "itemCode": "X-01",
  "actionId": "SIM_REGISTER",
  "params": {
    "quantity": 3
  },
  "requestId": "ev-dry-1",
  "entryPoint": "WEB"
}
```
响应 HTTP 200：
```json
{
  "executionId": "e1cefc8d-a873-41ae-9196-1083f44bc38d",
  "runId": "98ace272-bc96-4abb-8314-c74603da32a9",
  "intentId": "be38cbaf-64b8-4e81-8e4a-22642bb15d41",
  "previewId": "2127852a-6809-49a5-b4c9-048f989f20cd",
  "decision": "ALLOW",
  "reasonCode": null,
  "intentSummary": {
    "sandboxMode": "ISOLATED_SANDBOX",
    "organization": "ORG_A",
    "operator": "ont05_a_op",
    "target": {
      "objectCode": "SIM_ITEM",
      "itemCode": "X-01"
    },
    "objectRevision": 7,
    "targetQty": "3.0000",
    "params": {
      "quantity": "3.0000",
      "unit": "EA"
    },
    "versions": {
      "ruleVersion": 1,
      "ruleBindingVersion": 1,
      "functionVersion": 1,
      "functionBindingVersion": 1,
      "actionVersion": 1,
      "toolVersion": 1,
      "bindingVersion": 1,
      "policyVersion": "ONT05-POLICY-V1",
      "semanticVersion": "ONT05-SANDBOX-V1"
    },
    "ruleConclusion": "PASS",
    "policyVersion": "ONT05-POLICY-V1",
    "semanticVersion": "ONT05-SANDBOX-V1"
  },
  "versions": {
    "ruleVersion": 1,
    "ruleBindingVersion": 1,
    "functionVersion": 1,
    "functionBindingVersion": 1,
    "actionVersion": 1,
    "toolVersion": 1,
    "bindingVersion": 1,
    "policyVersion": "ONT05-POLICY-V1",
    "semanticVersion": "ONT05-SANDBOX-V1"
  },
  "targetQty": 3.0,
  "ruleConclusion": "PASS",
  "failureReason": null,
  "status": "VALID",
  "expiresAt": "2026-12-20T06:27:14.316021Z",
  "grantId": null,
  "simulationId": null,
  "draftId": null,
  "businessTaskId": null
}
```

## 2. 试算规则拒绝（A 操作员 · X-02 数量 0 且已关闭）
请求：
```json
{
  "objectCode": "SIM_ITEM",
  "itemCode": "X-02",
  "actionId": "SIM_REGISTER",
  "params": {
    "quantity": 0
  },
  "requestId": "ev-dry-2",
  "entryPoint": "WEB"
}
```
响应 HTTP 200：
```json
{
  "executionId": "45052a97-123c-47b7-9c82-fb338fd9b52e",
  "runId": "73034a46-ba66-4a65-b09e-fe5e990deb83",
  "intentId": "dd0a4548-72dc-4c4e-9c8d-427fd78915ae",
  "previewId": "1292ba77-14d3-4251-8a7d-488bcd139b09",
  "decision": "REJECTED",
  "reasonCode": "RULE_CLOSED",
  "intentSummary": {
    "sandboxMode": "ISOLATED_SANDBOX",
    "organization": "ORG_A",
    "operator": "ont05_a_op",
    "target": {
      "objectCode": "SIM_ITEM",
      "itemCode": "X-02"
    },
    "objectRevision": 1,
    "targetQty": "0.0000",
    "params": {
      "quantity": "0.0000",
      "unit": "EA"
    },
    "versions": {
      "ruleVersion": 1,
      "ruleBindingVersion": 1,
      "functionVersion": 1,
      "functionBindingVersion": 1,
      "actionVersion": 1,
      "toolVersion": 1,
      "bindingVersion": 1,
      "policyVersion": "ONT05-POLICY-V1",
      "semanticVersion": "ONT05-SANDBOX-V1"
    },
    "ruleConclusion": "REJECT",
    "policyVersion": "ONT05-POLICY-V1",
    "semanticVersion": "ONT05-SANDBOX-V1"
  },
  "versions": {
    "ruleVersion": 1,
    "ruleBindingVersion": 1,
    "functionVersion": 1,
    "functionBindingVersion": 1,
    "actionVersion": 1,
    "toolVersion": 1,
    "bindingVersion": 1,
    "policyVersion": "ONT05-POLICY-V1",
    "semanticVersion": "ONT05-SANDBOX-V1"
  },
  "targetQty": 0.0,
  "ruleConclusion": "REJECT",
  "failureReason": "RULE_CLOSED",
  "status": "INVALIDATED",
  "expiresAt": "2026-12-20T06:27:14.339207Z",
  "grantId": null,
  "simulationId": null,
  "draftId": null,
  "businessTaskId": null
}
```

## 3. 篡改参数拒绝（A 操作员把 A 的 X-01 数量改成 9）
请求：
```json
{
  "objectCode": "SIM_ITEM",
  "itemCode": "X-01",
  "actionId": "SIM_REGISTER",
  "params": {
    "quantity": 9
  },
  "requestId": "ev-tamper",
  "entryPoint": "WEB"
}
```
响应 HTTP 409：
```json
{
  "success": false,
  "error": "参数与权威值不一致（篡改拒绝）",
  "detail": null,
  "details": {
    "code": "TAMPERED_PARAMETER"
  }
}
```

## 4. 执行（C6 契约：授权后执行模拟登记）
请求：
```json
{
  "objectCode": "SIM_ITEM",
  "itemCode": "X-01",
  "actionId": "SIM_REGISTER",
  "params": {
    "quantity": 3
  },
  "requestId": "ev-ex1",
  "entryPoint": "WEB",
  "intentId": "be38cbaf-64b8-4e81-8e4a-22642bb15d41",
  "grantHandles": [
    "233bc1bb-533c-4508-8c86-3dd90ccd6630"
  ]
}
```
响应 HTTP 200：
```json
{
  "executionId": "e1cefc8d-a873-41ae-9196-1083f44bc38d",
  "runId": "98ace272-bc96-4abb-8314-c74603da32a9",
  "intentId": "be38cbaf-64b8-4e81-8e4a-22642bb15d41",
  "previewId": "2127852a-6809-49a5-b4c9-048f989f20cd",
  "decision": "SIMULATED",
  "reasonCode": null,
  "intentSummary": {
    "params": {
      "unit": "EA",
      "quantity": "3.0000"
    },
    "target": {
      "itemCode": "X-01",
      "objectCode": "SIM_ITEM"
    },
    "operator": "ont05_a_op",
    "versions": {
      "ruleVersion": 1,
      "toolVersion": 1,
      "actionVersion": 1,
      "policyVersion": "ONT05-POLICY-V1",
      "bindingVersion": 1,
      "functionVersion": 1,
      "semanticVersion": "ONT05-SANDBOX-V1",
      "ruleBindingVersion": 1,
      "functionBindingVersion": 1
    },
    "targetQty": "3.0000",
    "sandboxMode": "ISOLATED_SANDBOX",
    "organization": "ORG_A",
    "policyVersion": "ONT05-POLICY-V1",
    "objectRevision": 7,
    "ruleConclusion": "PASS",
    "semanticVersion": "ONT05-SANDBOX-V1"
  },
  "versions": {
    "ruleVersion": 1,
    "toolVersion": 1,
    "actionVersion": 1,
    "policyVersion": "ONT05-POLICY-V1",
    "bindingVersion": 1,
    "functionVersion": 1,
    "semanticVersion": "ONT05-SANDBOX-V1",
    "ruleBindingVersion": 1,
    "functionBindingVersion": 1
  },
  "targetQty": 3.0,
  "ruleConclusion": "PASS",
  "failureReason": null,
  "status": "SIMULATED",
  "expiresAt": "2026-12-20T06:17:14.364418Z",
  "grantId": "233bc1bb-533c-4508-8c86-3dd90ccd6630",
  "simulationId": "805209b8-7a77-41fb-8a10-d3ea5461c7a6",
  "draftId": null,
  "businessTaskId": null
}
```

契约核对：`executionId / runId / intentId / previewId / grantId / simulationId` 各自独立；
`draftId`、`businessTaskId` 始终为 `null`；响应不下发任何可重放秘密。

## 5. 运行时间线（脱敏标识 + 版本 + 原因）
```json
{
  "runId": "98ace272-bc96-4abb-8314-c74603da32a9",
  "intentId": "be38cbaf-64b8-4e81-8e4a-22642bb15d41",
  "executionId": "e1cefc8d-a873-41ae-9196-1083f44bc38d",
  "status": "SIMULATED",
  "reasonCode": null,
  "simulationId": "805209b8-7a77-41fb-8a10-d3ea5461c7a6",
  "grantId": "233bc1bb-533c-4508-8c86-3dd90ccd6630",
  "versions": {
    "ruleVersion": 1,
    "toolVersion": 1,
    "actionVersion": 1,
    "policyVersion": "ONT05-POLICY-V1",
    "bindingVersion": 1,
    "functionVersion": 1,
    "semanticVersion": "ONT05-SANDBOX-V1",
    "ruleBindingVersion": 1,
    "functionBindingVersion": 1
  },
  "events": [
    {
      "seq": 1,
      "stage": "DRY_RUN",
      "outcome": "PASS",
      "reasonCode": null,
      "versions": {
        "ruleVersion": 1,
        "toolVersion": 1,
        "actionVersion": 1,
        "policyVersion": "ONT05-POLICY-V1",
        "bindingVersion": 1,
        "functionVersion": 1,
        "semanticVersion": "ONT05-SANDBOX-V1",
        "ruleBindingVersion": 1,
        "functionBindingVersion": 1
      },
      "redactedRefs": {
        "orgRef": "ORG-b3e8778ee2",
        "itemRef": "ITEM-7c1d2b479f",
        "actorRef": "ACT-5efeec5b0e",
        "objectRef": "OBJ-77323d5025"
      },
      "createdTime": "2026-12-20T06:12:14.316021Z"
    },
    {
      "seq": 2,
      "stage": "AUTHORIZE",
      "outcome": "INFO",
      "reasonCode": "GRANT_REQUESTED",
      "versions": {
        "ruleVersion": 1,
        "toolVersion": 1,
        "actionVersion": 1,
        "policyVersion": "ONT05-POLICY-V1",
        "bindingVersion": 1,
        "functionVersion": 1,
        "semanticVersion": "ONT05-SANDBOX-V1"
      },
      "redactedRefs": {
        "orgRef": "ORG-b3e8778ee2",
        "itemRef": "ITEM-7c1d2b479f",
        "actorRef": "ACT-5efeec5b0e",
        "objectRef": "OBJ-77323d5025"
      },
      "createdTime": "2026-12-20T06:12:14.364418Z"
    },
    {
      "seq": 3,
      "stage": "AUTHORIZE",
      "outcome": "PASS",
      "reasonCode": null,
      "versions": {
        "ruleVersion": 1,
        "toolVersion": 1,
        "actionVersion": 1,
        "policyVersion": "ONT05-POLICY-V1",
        "bindingVersion": 1,
        "functionVersion": 1,
        "semanticVersion": "ONT05-SANDBOX-V1"
      },
      "redactedRefs": {
        "orgRef": "ORG-b3e8778ee2",
        "itemRef": "ITEM-7c1d2b479f",
        "actorRef": "ACT-5efeec5b0e",
        "objectRef": "OBJ-77323d5025"
      },
      "createdTime": "2026-12-20T06:12:14.378507Z"
    },
    {
      "seq": 4,
      "stage": "EXECUTE",
      "outcome": "INFO",
      "reasonCode": "CLAIMED",
      "versions": {
        "ruleVersion": 1,
        "toolVersion": 1,
        "actionVersion": 1,
        "policyVersion": "ONT05-POLICY-V1",
        "bindingVersion": 1,
        "functionVersion": 1,
        "semanticVersion": "ONT05-SANDBOX-V1",
        "ruleBindingVersion": 1,
        "functionBindingVersion": 1
      },
      "redactedRefs": {
        "orgRef": "ORG-b3e8778ee2",
        "itemRef": "ITEM-7c1d2b479f",
        "actorRef": "ACT-5efeec5b0e",
        "objectRef": "OBJ-77323d5025"
      },
      "createdTime": "2026-12-20T06:12:14.395776Z"
    },
    {
      "seq": 5,
      "stage": "EXECUTE",
      "outcome": "PASS",
      "reasonCode": null,
      "versions": {
        "ruleVersion": 1,
        "toolVersion": 1,
        "actionVersion": 1,
        "policyVersion": "ONT05-POLICY-V1",
        "bindingVersion": 1,
        "functionVersion": 1,
        "semanticVersion": "ONT05-SANDBOX-V1",
        "ruleBindingVersion": 1,
        "functionBindingVersion": 1
      },
      "redactedRefs": {
        "orgRef": "ORG-b3e8778ee2",
        "itemRef": "ITEM-7c1d2b479f",
        "actorRef": "ACT-5efeec5b0e",
        "objectRef": "OBJ-77323d5025"
      },
      "createdTime": "2026-12-20T06:12:14.399355Z"
    }
  ],
  "createdTime": "2026-12-20T06:12:14.316021Z",
  "updatedTime": "2026-12-20T06:12:14.399355Z",
  "finishedTime": "2026-12-20T06:12:14.399355Z"
}
```

## 6. 撤销后执行被拒（C03）
```json
{
  "approveStatus": "APPROVED",
  "revokeStatus": "REVOKED",
  "revokeReason": "evidence revoke",
  "executeAfterRevoke": {
    "status": 409,
    "response": {
      "success": false,
      "error": "沙箱执行被拒绝",
      "detail": null,
      "details": {
        "code": "GRANT_REVOKED",
        "decision": "REJECTED",
        "intentId": "b9b98248-32d6-4dbe-b046-eb9e5ef264a1",
        "runId": "be4e486b-1810-42ac-bb2b-aff2f752ad47",
        "executionId": "6a7fc382-6c99-4ae4-9d8a-d00208e52e55"
      }
    }
  }
}
```

## 7. 能力与绑定清单样例
```json
{
  "capabilities": [
    {
      "id": 3,
      "kind": "ACTION",
      "name": "SIM_REGISTER",
      "version": 1,
      "handlerRef": "action_sim_register",
      "description": "sandbox action SIM_REGISTER",
      "paramsSchema": {
        "types": {
          "unit": "string",
          "quantity": "number"
        },
        "units": {
          "unit": [
            "EA",
            "PCS"
          ]
        },
        "defaults": {
          "unit": "EA"
        },
        "required": [
          "quantity"
        ],
        "maxLength": {
          "unit": 8
        },
        "allowedFields": [
          "quantity",
          "unit"
        ]
      },
      "status": "ENABLED",
      "disabledReason": null,
      "available": true,
      "createdBy": "ont05_seed",
      "createdTime": "2026-12-20T06:12:13.802698Z",
      "updatedTime": null
    },
    {
      "id": 2,
      "kind": "FUNCTION",
      "name": "AVAILABLE_QTY",
      "version": 1,
      "handlerRef": "fn_available_qty",
      "description": "sandbox function AVAILABLE_QTY",
      "paramsSchema": {},
      "status": "ENABLED",
      "disabledReason": null,
      "available": true,
      "createdBy": "ont05_seed",
      "createdTime": "2026-12-20T06:12:13.802339Z",
      "updatedTime": null
    },
    {
      "id": 1,
      "kind": "RULE",
      "name": "POSITIVE_OPEN",
      "version": 1,
      "handlerRef": "rule_positive_open",
      "description": "sandbox rule POSITIVE_OPEN",
      "paramsSchema": {},
      "status": "ENABLED",
      "disabledReason": null,
      "available": true,
      "createdBy": "ont05_seed",
      "createdTime": "2026-12-20T06:12:13.801142Z",
      "updatedTime": null
    }
  ],
  "bindings": [
    {
      "id": 3,
      "objectCode": "SIM_ITEM",
      "kind": "ACTION",
      "capabilityName": "SIM_REGISTER",
      "capabilityId": 3,
      "capabilityVersion": 1,
      "capabilityStatus": "ENABLED",
      "disabledReason": null,
      "allowedRoles": [
        "ONT05_OPERATOR"
      ],
      "enabled": true,
      "effectiveAvailable": true,
      "revision": 1,
      "updatedBy": "ont05_seed",
      "updatedTime": "2026-12-20T06:12:13.804757Z"
    },
    {
      "id": 2,
      "objectCode": "SIM_ITEM",
      "kind": "FUNCTION",
      "capabilityName": "AVAILABLE_QTY",
      "capabilityId": 2,
      "capabilityVersion": 1,
      "capabilityStatus": "ENABLED",
      "disabledReason": null,
      "allowedRoles": [
        "ONT05_OPERATOR"
      ],
      "enabled": true,
      "effectiveAvailable": true,
      "revision": 1,
      "updatedBy": "ont05_seed",
      "updatedTime": "2026-12-20T06:12:13.804356Z"
    },
    {
      "id": 1,
      "objectCode": "SIM_ITEM",
      "kind": "RULE",
      "capabilityName": "POSITIVE_OPEN",
      "capabilityId": 1,
      "capabilityVersion": 1,
      "capabilityStatus": "ENABLED",
      "disabledReason": null,
      "allowedRoles": [
        "ONT05_OPERATOR"
      ],
      "enabled": true,
      "effectiveAvailable": true,
      "revision": 1,
      "updatedBy": "ont05_seed",
      "updatedTime": "2026-12-20T06:12:13.803289Z"
    }
  ]
}
```

## 8. 采集结束时的真实业务表计数（隔离测试库）
```json
{
  "procurement_chase_draft": 0,
  "procurement_chase_line": 0,
  "procurement_rfq_draft": 0,
  "workflow_instance": 0,
  "workflow_outbox": 0,
  "business_command": 0,
  "audit_log": 0
}
```

