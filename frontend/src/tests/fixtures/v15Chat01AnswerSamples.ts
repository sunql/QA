/**
 * CHAT-01 标准响应样本的**真实后端响应快照**（V1.5.1 A 线）。
 *
 * 这些负载是后端 `app/services/answer_sample_service.py` 的**逐字输出**（导出时刻
 * 2026-12-23，锚点日 2026-12-14，单位件），不是手写的近似值 ⇒ 前端组件测试
 * 渲染的就是真服务端形状。
 *
 * 真值锚点（总控 §9.1）：A 共 2 行 60 件；追问甲 1 行 30 件；A+B 3 行 140 件；
 * 生产同期间两行计划 100/50、完成 80/30 ⇒ 110/150 = 73.33%；零总计划 ⇒ 无数据。
 *
 * 重新生成：见 `Harness/changes/2026-12-23-v15-chat01/verification.md` 的
 * 「样本快照再生成」一节（后端一条命令导出 → 本文件覆盖）。
 *
 * ⚠️ 样本是**演练数据**，不是已核定的业务口径。
 */

export const CHAT01_SAMPLE_RESPONSES: Record<string, unknown> = {
  "procurementA": {
    "asOfDate": "2026-12-14",
    "cardVersion": "v1",
    "chartOption": {
      "grid": {
        "bottom": 32,
        "containLabel": true,
        "left": 48,
        "right": 48,
        "top": 40
      },
      "series": [
        {
          "data": [
            30,
            30
          ],
          "label": {
            "formatter": "{c}",
            "position": "top",
            "show": true
          },
          "name": "未交量",
          "type": "bar"
        }
      ],
      "title": {
        "text": "未交量 按 供应商"
      },
      "tooltip": {
        "trigger": "axis"
      },
      "xAxis": {
        "data": [
          "乙",
          "甲"
        ],
        "name": "供应商",
        "type": "category"
      },
      "yAxis": {
        "type": "value"
      }
    },
    "chartType": "bar",
    "columns": [
      {
        "field": "orgCode",
        "label": "组织"
      },
      {
        "field": "poNo",
        "label": "订单号"
      },
      {
        "field": "poLine",
        "label": "行号"
      },
      {
        "field": "supplier",
        "label": "供应商"
      },
      {
        "field": "promiseDate",
        "label": "承诺日"
      },
      {
        "field": "orderedQty",
        "label": "订购量"
      },
      {
        "field": "receivedQty",
        "label": "净收货"
      },
      {
        "field": "openQty",
        "label": "未交量"
      },
      {
        "field": "unit",
        "label": "单位"
      }
    ],
    "conclusion": "共 2 行逾期未交，合计 60 件",
    "dataset": "procurement_sample",
    "detail": null,
    "evidence": [],
    "evidenceState": "MISSING",
    "executionId": null,
    "filters": {
      "organizationCodes": [
        "A"
      ],
      "period": null,
      "siteCode": null,
      "supplierKeys": [],
      "unit": "件"
    },
    "limit": 20,
    "metrics": [
      {
        "key": "overdueLines",
        "label": "逾期行数",
        "unit": null,
        "value": 2
      },
      {
        "key": "overdueQty",
        "label": "逾期未交量",
        "unit": "件",
        "value": 60
      },
      {
        "key": "missingDateLines",
        "label": "缺日期异常行数",
        "unit": null,
        "value": 1
      },
      {
        "key": "dueTodayLines",
        "label": "今日到期行数",
        "unit": null,
        "value": 1
      },
      {
        "key": "excludedClosedLines",
        "label": "已关闭排除行数",
        "unit": null,
        "value": 1
      },
      {
        "key": "settledLines",
        "label": "已结清行数",
        "unit": null,
        "value": 1
      }
    ],
    "mixedUnits": false,
    "offset": 0,
    "otherUnitRows": [],
    "reason": null,
    "rows": [
      {
        "openQty": 30,
        "orderedQty": 80,
        "orgCode": "A",
        "poLine": 10,
        "poNo": "PO04",
        "promiseDate": "2026-12-11",
        "receivedQty": 50,
        "supplier": "乙",
        "unit": "件"
      },
      {
        "openQty": 30,
        "orderedQty": 100,
        "orgCode": "A",
        "poLine": 10,
        "poNo": "PO01",
        "promiseDate": "2026-12-13",
        "receivedQty": 70,
        "supplier": "甲",
        "unit": "件"
      }
    ],
    "sortBy": "promiseDate",
    "sortOrder": "asc",
    "state": "READY",
    "tableOption": null,
    "total": 2,
    "unit": "件",
    "visualRationale": {
      "code": "CHAT01_CATEGORY_BAR",
      "params": {
        "kind": "bar"
      }
    }
  },
  "procurementAB": {
    "asOfDate": "2026-12-14",
    "cardVersion": "v1",
    "chartOption": {
      "grid": {
        "bottom": 32,
        "containLabel": true,
        "left": 48,
        "right": 48,
        "top": 40
      },
      "series": [
        {
          "data": [
            30,
            110
          ],
          "label": {
            "formatter": "{c}",
            "position": "top",
            "show": true
          },
          "name": "未交量",
          "type": "bar"
        }
      ],
      "title": {
        "text": "未交量 按 供应商"
      },
      "tooltip": {
        "trigger": "axis"
      },
      "xAxis": {
        "data": [
          "乙",
          "甲"
        ],
        "name": "供应商",
        "type": "category"
      },
      "yAxis": {
        "type": "value"
      }
    },
    "chartType": "bar",
    "columns": [
      {
        "field": "orgCode",
        "label": "组织"
      },
      {
        "field": "poNo",
        "label": "订单号"
      },
      {
        "field": "poLine",
        "label": "行号"
      },
      {
        "field": "supplier",
        "label": "供应商"
      },
      {
        "field": "promiseDate",
        "label": "承诺日"
      },
      {
        "field": "orderedQty",
        "label": "订购量"
      },
      {
        "field": "receivedQty",
        "label": "净收货"
      },
      {
        "field": "openQty",
        "label": "未交量"
      },
      {
        "field": "unit",
        "label": "单位"
      }
    ],
    "conclusion": "共 3 行逾期未交，合计 140 件",
    "dataset": "procurement_sample",
    "detail": null,
    "evidence": [],
    "evidenceState": "MISSING",
    "executionId": null,
    "filters": {
      "organizationCodes": [
        "A",
        "B"
      ],
      "period": null,
      "siteCode": null,
      "supplierKeys": [],
      "unit": "件"
    },
    "limit": 20,
    "metrics": [
      {
        "key": "overdueLines",
        "label": "逾期行数",
        "unit": null,
        "value": 3
      },
      {
        "key": "overdueQty",
        "label": "逾期未交量",
        "unit": "件",
        "value": 140
      },
      {
        "key": "missingDateLines",
        "label": "缺日期异常行数",
        "unit": null,
        "value": 1
      },
      {
        "key": "dueTodayLines",
        "label": "今日到期行数",
        "unit": null,
        "value": 1
      },
      {
        "key": "excludedClosedLines",
        "label": "已关闭排除行数",
        "unit": null,
        "value": 1
      },
      {
        "key": "settledLines",
        "label": "已结清行数",
        "unit": null,
        "value": 1
      }
    ],
    "mixedUnits": false,
    "offset": 0,
    "otherUnitRows": [],
    "reason": null,
    "rows": [
      {
        "openQty": 30,
        "orderedQty": 80,
        "orgCode": "A",
        "poLine": 10,
        "poNo": "PO04",
        "promiseDate": "2026-12-11",
        "receivedQty": 50,
        "supplier": "乙",
        "unit": "件"
      },
      {
        "openQty": 80,
        "orderedQty": 100,
        "orgCode": "B",
        "poLine": 10,
        "poNo": "PO01",
        "promiseDate": "2026-12-12",
        "receivedQty": 20,
        "supplier": "甲",
        "unit": "件"
      },
      {
        "openQty": 30,
        "orderedQty": 100,
        "orgCode": "A",
        "poLine": 10,
        "poNo": "PO01",
        "promiseDate": "2026-12-13",
        "receivedQty": 70,
        "supplier": "甲",
        "unit": "件"
      }
    ],
    "sortBy": "promiseDate",
    "sortOrder": "asc",
    "state": "READY",
    "tableOption": null,
    "total": 3,
    "unit": "件",
    "visualRationale": {
      "code": "CHAT01_CATEGORY_BAR",
      "params": {
        "kind": "bar"
      }
    }
  },
  "procurementABPage2": {
    "asOfDate": "2026-12-14",
    "cardVersion": "v1",
    "chartOption": {
      "grid": {
        "bottom": 32,
        "containLabel": true,
        "left": 48,
        "right": 48,
        "top": 40
      },
      "series": [
        {
          "data": [
            30,
            110
          ],
          "label": {
            "formatter": "{c}",
            "position": "top",
            "show": true
          },
          "name": "未交量",
          "type": "bar"
        }
      ],
      "title": {
        "text": "未交量 按 供应商"
      },
      "tooltip": {
        "trigger": "axis"
      },
      "xAxis": {
        "data": [
          "乙",
          "甲"
        ],
        "name": "供应商",
        "type": "category"
      },
      "yAxis": {
        "type": "value"
      }
    },
    "chartType": "bar",
    "columns": [
      {
        "field": "orgCode",
        "label": "组织"
      },
      {
        "field": "poNo",
        "label": "订单号"
      },
      {
        "field": "poLine",
        "label": "行号"
      },
      {
        "field": "supplier",
        "label": "供应商"
      },
      {
        "field": "promiseDate",
        "label": "承诺日"
      },
      {
        "field": "orderedQty",
        "label": "订购量"
      },
      {
        "field": "receivedQty",
        "label": "净收货"
      },
      {
        "field": "openQty",
        "label": "未交量"
      },
      {
        "field": "unit",
        "label": "单位"
      }
    ],
    "conclusion": "共 3 行逾期未交，合计 140 件",
    "dataset": "procurement_sample",
    "detail": null,
    "evidence": [],
    "evidenceState": "MISSING",
    "executionId": null,
    "filters": {
      "organizationCodes": [
        "A",
        "B"
      ],
      "period": null,
      "siteCode": null,
      "supplierKeys": [],
      "unit": "件"
    },
    "limit": 2,
    "metrics": [
      {
        "key": "overdueLines",
        "label": "逾期行数",
        "unit": null,
        "value": 3
      },
      {
        "key": "overdueQty",
        "label": "逾期未交量",
        "unit": "件",
        "value": 140
      },
      {
        "key": "missingDateLines",
        "label": "缺日期异常行数",
        "unit": null,
        "value": 1
      },
      {
        "key": "dueTodayLines",
        "label": "今日到期行数",
        "unit": null,
        "value": 1
      },
      {
        "key": "excludedClosedLines",
        "label": "已关闭排除行数",
        "unit": null,
        "value": 1
      },
      {
        "key": "settledLines",
        "label": "已结清行数",
        "unit": null,
        "value": 1
      }
    ],
    "mixedUnits": false,
    "offset": 2,
    "otherUnitRows": [],
    "reason": null,
    "rows": [
      {
        "openQty": 30,
        "orderedQty": 100,
        "orgCode": "A",
        "poLine": 10,
        "poNo": "PO01",
        "promiseDate": "2026-12-13",
        "receivedQty": 70,
        "supplier": "甲",
        "unit": "件"
      }
    ],
    "sortBy": "promiseDate",
    "sortOrder": "asc",
    "state": "READY",
    "tableOption": null,
    "total": 3,
    "unit": "件",
    "visualRationale": {
      "code": "CHAT01_CATEGORY_BAR",
      "params": {
        "kind": "bar"
      }
    }
  },
  "procurementAJa": {
    "asOfDate": "2026-12-14",
    "cardVersion": "v1",
    "chartOption": {
      "grid": {
        "bottom": 32,
        "containLabel": true,
        "left": 48,
        "right": 48,
        "top": 40
      },
      "series": [
        {
          "data": [
            30
          ],
          "label": {
            "formatter": "{c}",
            "position": "top",
            "show": true
          },
          "name": "未交量",
          "type": "bar"
        }
      ],
      "title": {
        "text": "未交量 按 供应商"
      },
      "tooltip": {
        "trigger": "axis"
      },
      "xAxis": {
        "data": [
          "甲"
        ],
        "name": "供应商",
        "type": "category"
      },
      "yAxis": {
        "type": "value"
      }
    },
    "chartType": "bar",
    "columns": [
      {
        "field": "orgCode",
        "label": "组织"
      },
      {
        "field": "poNo",
        "label": "订单号"
      },
      {
        "field": "poLine",
        "label": "行号"
      },
      {
        "field": "supplier",
        "label": "供应商"
      },
      {
        "field": "promiseDate",
        "label": "承诺日"
      },
      {
        "field": "orderedQty",
        "label": "订购量"
      },
      {
        "field": "receivedQty",
        "label": "净收货"
      },
      {
        "field": "openQty",
        "label": "未交量"
      },
      {
        "field": "unit",
        "label": "单位"
      }
    ],
    "conclusion": "共 1 行逾期未交，合计 30 件",
    "dataset": "procurement_sample",
    "detail": null,
    "evidence": [],
    "evidenceState": "MISSING",
    "executionId": null,
    "filters": {
      "organizationCodes": [
        "A"
      ],
      "period": null,
      "siteCode": null,
      "supplierKeys": [
        "甲"
      ],
      "unit": "件"
    },
    "limit": 20,
    "metrics": [
      {
        "key": "overdueLines",
        "label": "逾期行数",
        "unit": null,
        "value": 1
      },
      {
        "key": "overdueQty",
        "label": "逾期未交量",
        "unit": "件",
        "value": 30
      },
      {
        "key": "missingDateLines",
        "label": "缺日期异常行数",
        "unit": null,
        "value": 0
      },
      {
        "key": "dueTodayLines",
        "label": "今日到期行数",
        "unit": null,
        "value": 1
      },
      {
        "key": "excludedClosedLines",
        "label": "已关闭排除行数",
        "unit": null,
        "value": 0
      },
      {
        "key": "settledLines",
        "label": "已结清行数",
        "unit": null,
        "value": 0
      }
    ],
    "mixedUnits": false,
    "offset": 0,
    "otherUnitRows": [],
    "reason": null,
    "rows": [
      {
        "openQty": 30,
        "orderedQty": 100,
        "orgCode": "A",
        "poLine": 10,
        "poNo": "PO01",
        "promiseDate": "2026-12-13",
        "receivedQty": 70,
        "supplier": "甲",
        "unit": "件"
      }
    ],
    "sortBy": "promiseDate",
    "sortOrder": "asc",
    "state": "READY",
    "tableOption": null,
    "total": 1,
    "unit": "件",
    "visualRationale": {
      "code": "CHAT01_CATEGORY_BAR",
      "params": {
        "kind": "bar"
      }
    }
  },
  "procurementMixed": {
    "asOfDate": "2026-12-14",
    "cardVersion": "v1",
    "chartOption": {
      "columnLabels": {
        "openQty": "未交量",
        "orderedQty": "订购量",
        "orgCode": "组织",
        "poLine": "行号",
        "poNo": "订单号",
        "promiseDate": "承诺日",
        "receivedQty": "净收货",
        "supplier": "供应商",
        "unit": "单位"
      },
      "columns": [
        "orgCode",
        "poNo",
        "poLine",
        "supplier",
        "promiseDate",
        "orderedQty",
        "receivedQty",
        "openQty",
        "unit"
      ],
      "rows": []
    },
    "chartType": "table",
    "columns": [
      {
        "field": "orgCode",
        "label": "组织"
      },
      {
        "field": "poNo",
        "label": "订单号"
      },
      {
        "field": "poLine",
        "label": "行号"
      },
      {
        "field": "supplier",
        "label": "供应商"
      },
      {
        "field": "promiseDate",
        "label": "承诺日"
      },
      {
        "field": "orderedQty",
        "label": "订购量"
      },
      {
        "field": "receivedQty",
        "label": "净收货"
      },
      {
        "field": "openQty",
        "label": "未交量"
      },
      {
        "field": "unit",
        "label": "单位"
      }
    ],
    "conclusion": "共 3 行逾期未交，合计 140 件",
    "dataset": "procurement_sample",
    "detail": null,
    "evidence": [],
    "evidenceState": "MISSING",
    "executionId": null,
    "filters": {
      "organizationCodes": [
        "A",
        "B"
      ],
      "period": null,
      "siteCode": null,
      "supplierKeys": [],
      "unit": "件"
    },
    "limit": 20,
    "metrics": [
      {
        "key": "overdueLines",
        "label": "逾期行数",
        "unit": null,
        "value": 3
      },
      {
        "key": "overdueQty",
        "label": "逾期未交量",
        "unit": "件",
        "value": 140
      },
      {
        "key": "missingDateLines",
        "label": "缺日期异常行数",
        "unit": null,
        "value": 1
      },
      {
        "key": "dueTodayLines",
        "label": "今日到期行数",
        "unit": null,
        "value": 1
      },
      {
        "key": "excludedClosedLines",
        "label": "已关闭排除行数",
        "unit": null,
        "value": 1
      },
      {
        "key": "settledLines",
        "label": "已结清行数",
        "unit": null,
        "value": 1
      }
    ],
    "mixedUnits": true,
    "offset": 0,
    "otherUnitRows": [
      {
        "openQty": 5,
        "orderedQty": 5,
        "orgCode": "A",
        "poLine": 10,
        "poNo": "PO06",
        "promiseDate": "2026-12-13",
        "receivedQty": 0,
        "supplier": "丙",
        "unit": "箱"
      }
    ],
    "reason": null,
    "rows": [
      {
        "openQty": 30,
        "orderedQty": 80,
        "orgCode": "A",
        "poLine": 10,
        "poNo": "PO04",
        "promiseDate": "2026-12-11",
        "receivedQty": 50,
        "supplier": "乙",
        "unit": "件"
      },
      {
        "openQty": 80,
        "orderedQty": 100,
        "orgCode": "B",
        "poLine": 10,
        "poNo": "PO01",
        "promiseDate": "2026-12-12",
        "receivedQty": 20,
        "supplier": "甲",
        "unit": "件"
      },
      {
        "openQty": 30,
        "orderedQty": 100,
        "orgCode": "A",
        "poLine": 10,
        "poNo": "PO01",
        "promiseDate": "2026-12-13",
        "receivedQty": 70,
        "supplier": "甲",
        "unit": "件"
      }
    ],
    "sortBy": "promiseDate",
    "sortOrder": "asc",
    "state": "READY",
    "tableOption": null,
    "total": 3,
    "unit": "件",
    "visualRationale": {
      "code": "CHAT01_MIXED_UNITS_TABLE",
      "params": {
        "kind": "table"
      }
    }
  },
  "procurementTrend": {
    "asOfDate": "2026-12-14",
    "cardVersion": "v1",
    "chartOption": {
      "grid": {
        "bottom": 32,
        "containLabel": true,
        "left": 48,
        "right": 48,
        "top": 40
      },
      "series": [
        {
          "connectNulls": true,
          "data": [
            30,
            80,
            30
          ],
          "label": {
            "formatter": "{c}",
            "position": "top",
            "show": true
          },
          "name": "未交量",
          "type": "line"
        }
      ],
      "title": {
        "text": "未交量 按 承诺日"
      },
      "tooltip": {
        "trigger": "axis"
      },
      "xAxis": {
        "data": [
          "2026-12-11",
          "2026-12-12",
          "2026-12-13"
        ],
        "name": "承诺日",
        "type": "category"
      },
      "yAxis": {
        "type": "value"
      }
    },
    "chartType": "line",
    "columns": [
      {
        "field": "orgCode",
        "label": "组织"
      },
      {
        "field": "poNo",
        "label": "订单号"
      },
      {
        "field": "poLine",
        "label": "行号"
      },
      {
        "field": "supplier",
        "label": "供应商"
      },
      {
        "field": "promiseDate",
        "label": "承诺日"
      },
      {
        "field": "orderedQty",
        "label": "订购量"
      },
      {
        "field": "receivedQty",
        "label": "净收货"
      },
      {
        "field": "openQty",
        "label": "未交量"
      },
      {
        "field": "unit",
        "label": "单位"
      }
    ],
    "conclusion": "共 3 行逾期未交，合计 140 件",
    "dataset": "procurement_sample",
    "detail": null,
    "evidence": [],
    "evidenceState": "MISSING",
    "executionId": null,
    "filters": {
      "organizationCodes": [
        "A",
        "B"
      ],
      "period": null,
      "siteCode": null,
      "supplierKeys": [],
      "unit": "件"
    },
    "limit": 20,
    "metrics": [
      {
        "key": "overdueLines",
        "label": "逾期行数",
        "unit": null,
        "value": 3
      },
      {
        "key": "overdueQty",
        "label": "逾期未交量",
        "unit": "件",
        "value": 140
      },
      {
        "key": "missingDateLines",
        "label": "缺日期异常行数",
        "unit": null,
        "value": 1
      },
      {
        "key": "dueTodayLines",
        "label": "今日到期行数",
        "unit": null,
        "value": 1
      },
      {
        "key": "excludedClosedLines",
        "label": "已关闭排除行数",
        "unit": null,
        "value": 1
      },
      {
        "key": "settledLines",
        "label": "已结清行数",
        "unit": null,
        "value": 1
      }
    ],
    "mixedUnits": false,
    "offset": 0,
    "otherUnitRows": [],
    "reason": null,
    "rows": [
      {
        "openQty": 30,
        "orderedQty": 80,
        "orgCode": "A",
        "poLine": 10,
        "poNo": "PO04",
        "promiseDate": "2026-12-11",
        "receivedQty": 50,
        "supplier": "乙",
        "unit": "件"
      },
      {
        "openQty": 80,
        "orderedQty": 100,
        "orgCode": "B",
        "poLine": 10,
        "poNo": "PO01",
        "promiseDate": "2026-12-12",
        "receivedQty": 20,
        "supplier": "甲",
        "unit": "件"
      },
      {
        "openQty": 30,
        "orderedQty": 100,
        "orgCode": "A",
        "poLine": 10,
        "poNo": "PO01",
        "promiseDate": "2026-12-13",
        "receivedQty": 70,
        "supplier": "甲",
        "unit": "件"
      }
    ],
    "sortBy": "promiseDate",
    "sortOrder": "asc",
    "state": "READY",
    "tableOption": null,
    "total": 3,
    "unit": "件",
    "visualRationale": {
      "code": "CHAT01_TIME_SERIES_TREND",
      "params": {
        "kind": "line"
      }
    }
  },
  "production": {
    "asOfDate": "2026-12-14",
    "cardVersion": "v1",
    "chartOption": {
      "grid": {
        "bottom": 56,
        "containLabel": true,
        "left": 48,
        "right": 48,
        "top": 40
      },
      "legend": {
        "bottom": 0,
        "show": true,
        "type": "scroll"
      },
      "series": [
        {
          "data": [
            100,
            50
          ],
          "label": {
            "formatter": "{c}",
            "position": "top",
            "show": true
          },
          "name": "计划量",
          "type": "bar"
        },
        {
          "data": [
            80,
            30
          ],
          "label": {
            "formatter": "{c}",
            "position": "top",
            "show": true
          },
          "name": "完成量",
          "type": "bar"
        }
      ],
      "title": {
        "text": "计划与完成对比"
      },
      "tooltip": {
        "trigger": "axis"
      },
      "xAxis": {
        "data": [
          "PLAN-L1",
          "PLAN-L2"
        ],
        "name": "计划行",
        "type": "category"
      },
      "yAxis": {
        "type": "value"
      }
    },
    "chartType": "bar",
    "columns": [
      {
        "field": "lineKey",
        "label": "计划行"
      },
      {
        "field": "plannedQty",
        "label": "计划量"
      },
      {
        "field": "completedQty",
        "label": "完成量"
      },
      {
        "field": "unit",
        "label": "单位"
      }
    ],
    "conclusion": "合计完成 110 / 合计计划 150 = 73.33%",
    "dataset": "production_sample",
    "detail": null,
    "evidence": [],
    "evidenceState": "MISSING",
    "executionId": null,
    "filters": {
      "organizationCodes": [],
      "period": "2026-12",
      "siteCode": "PLANT-1",
      "supplierKeys": [],
      "unit": "件"
    },
    "limit": 20,
    "metrics": [
      {
        "key": "plannedQty",
        "label": "计划合计",
        "unit": "件",
        "value": 150
      },
      {
        "key": "completedQty",
        "label": "完成合计",
        "unit": "件",
        "value": 110
      },
      {
        "key": "completionRate",
        "label": "达成率",
        "unit": "%",
        "value": 73.33
      }
    ],
    "mixedUnits": false,
    "offset": 0,
    "otherUnitRows": [],
    "reason": null,
    "rows": [
      {
        "completedQty": 80,
        "lineKey": "PLAN-L1",
        "plannedQty": 100,
        "unit": "件"
      },
      {
        "completedQty": 30,
        "lineKey": "PLAN-L2",
        "plannedQty": 50,
        "unit": "件"
      }
    ],
    "sortBy": null,
    "sortOrder": null,
    "state": "READY",
    "tableOption": null,
    "total": 2,
    "unit": "件",
    "visualRationale": {
      "code": "CHAT01_CATEGORY_BAR",
      "params": {
        "kind": "bar"
      }
    }
  },
  "productionZero": {
    "asOfDate": "2026-12-14",
    "cardVersion": "v1",
    "chartOption": {
      "columnLabels": {
        "completedQty": "完成量",
        "lineKey": "计划行",
        "plannedQty": "计划量",
        "unit": "单位"
      },
      "columns": [
        "lineKey",
        "plannedQty",
        "completedQty",
        "unit"
      ],
      "rows": []
    },
    "chartType": "table",
    "columns": [
      {
        "field": "lineKey",
        "label": "计划行"
      },
      {
        "field": "plannedQty",
        "label": "计划量"
      },
      {
        "field": "completedQty",
        "label": "完成量"
      },
      {
        "field": "unit",
        "label": "单位"
      }
    ],
    "conclusion": "总计划为 0，无达成率",
    "dataset": "production_sample",
    "detail": "总计划为 0，不计算达成率",
    "evidence": [],
    "evidenceState": "MISSING",
    "executionId": null,
    "filters": {
      "organizationCodes": [],
      "period": "2026-12",
      "siteCode": "PLANT-1",
      "supplierKeys": [],
      "unit": "件"
    },
    "limit": 20,
    "metrics": [
      {
        "key": "plannedQty",
        "label": "计划合计",
        "unit": "件",
        "value": 0
      },
      {
        "key": "completedQty",
        "label": "完成合计",
        "unit": "件",
        "value": 0
      },
      {
        "key": "completionRate",
        "label": "达成率",
        "unit": "%",
        "value": null
      }
    ],
    "mixedUnits": false,
    "offset": 0,
    "otherUnitRows": [],
    "reason": "ZERO_TOTAL_PLAN",
    "rows": [
      {
        "completedQty": 0,
        "lineKey": "PLAN-L1",
        "plannedQty": 0,
        "unit": "件"
      },
      {
        "completedQty": 0,
        "lineKey": "PLAN-L2",
        "plannedQty": 0,
        "unit": "件"
      }
    ],
    "sortBy": null,
    "sortOrder": null,
    "state": "EMPTY",
    "tableOption": null,
    "total": 2,
    "unit": "件",
    "visualRationale": {
      "code": "CHAT01_ZERO_PLAN_TABLE",
      "params": {
        "kind": "table"
      }
    }
  }
};
