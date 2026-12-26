/** CHAT-01 V1.5.2 · 真实运行结果 → 回答卡片 契约测试。
 *
 * 覆盖：
 * - 规范化映射（OVERDUE_OPEN_LINES / RATIO_AGGREGATE）：数字逐字取服务端，不重算；
 * - 授权范围：缺失 ⇒ UNAVAILABLE；越界行 ⇒ SCOPE_VIOLATION 全隐藏；无组织 ⇒ EMPTY；
 * - 显式降级标记：服务端降级原因 + 模型不可用 + 旧消息缺真实运行字段；
 * - 协议优先级：`answerCard` > `applicationRun` > 旧字段（降级）；
 * - 证据版本：字符串版本（如 v1）原样保留。
 */

import { describe, expect, it } from "vitest";
import { normalizeAnswerCard } from "../utils/answerCard";
import { answerCardFromApplicationRun } from "../utils/answerRunCard";
import { answerCardFromChatMessage } from "../utils/answerCardMessage";
import { V152_CANONICAL_CARD, V152_RUN_CARDS } from "./fixtures/v152Chat01RunCards";
import type { AnswerCardModel } from "../types/answerCard";

function cardOf(raw: unknown): AnswerCardModel {
  const card = normalizeAnswerCard(raw);
  if (!card) throw new Error("卡片归一化失败");
  return card;
}

function metricValue(card: AnswerCardModel, key: string): unknown {
  const metric = card.metrics.find((item) => item.key === key);
  if (!metric) throw new Error(`缺少指标 ${key}`);
  return metric.value;
}

describe("answerCardFromApplicationRun · 采购 OVERDUE_OPEN_LINES", () => {
  it("A 范围映射为 2 行 60 件（逐字取服务端，不从行重算）", () => {
    const card = answerCardFromApplicationRun(V152_RUN_CARDS.procurementA);
    if (!card) throw new Error("应生成卡片");
    expect(card.protocolVersion).toBe("chat01-card/v2");
    expect(card.state).toBe("READY");
    expect(card.degraded).toBe(false);
    expect(card.runId).toBe("run-proc-a-001");
    expect(card.executionId).toBe("exec-proc-a-001");
    expect(metricValue(card, "overdueLines")).toBe(2);
    expect(metricValue(card, "overdueQty")).toBe(60);
    expect(card.total).toBe(2);
    expect(card.scope.organizationCodes).toEqual(["A"]);
    expect(card.rows).toHaveLength(2);
    expect(card.asOfDate).toBe("2026-12-14");
    // 证据：条款版本（字符串 v1 原样保留）+ 数据来源分开
    expect(card.evidenceState).toBe("PRESENT");
    const policy = card.evidence.find((item) => item.kind === "policy");
    expect(policy?.versionId).toBe("v1");
    expect(policy?.handle).toBe("ont06_policy_v1.pdf");
    expect(card.evidence.some((item) => item.kind === "data")).toBe(true);
  });

  it("总量来自服务端字段——行集缺失时仍呈现服务端 total 并标降级", () => {
    const raw = structuredClone(V152_RUN_CARDS.procurementA) as Record<string, any>;
    delete raw.result.rows;
    const card = answerCardFromApplicationRun(raw);
    if (!card) throw new Error("应生成卡片");
    expect(card.total).toBe(2);
    expect(metricValue(card, "overdueQty")).toBe(60);
    expect(card.rows).toEqual([]);
    expect(card.degraded).toBe(true);
    expect(card.degradationReasons).toContain("ROWS_MISSING");
  });

  it("追问甲（1 行 30 件）与 A+B（3 行 140 件）透传服务端范围", () => {
    const ja = answerCardFromApplicationRun(V152_RUN_CARDS.procurementFollowupJa);
    const ab = answerCardFromApplicationRun(V152_RUN_CARDS.procurementAB);
    if (!ja || !ab) throw new Error("应生成卡片");
    expect(metricValue(ja, "overdueQty")).toBe(30);
    expect(ja.scope.supplierKeys).toEqual(["甲"]);
    expect(metricValue(ab, "overdueQty")).toBe(140);
    expect(ab.scope.organizationCodes).toEqual(["A", "B"]);
    expect(ab.total).toBe(3);
  });

  it("单位混合：overdueQty 为 null 不补零，强制回退表格（不混加）", () => {
    const card = answerCardFromApplicationRun(V152_RUN_CARDS.procurementMixed);
    if (!card) throw new Error("应生成卡片");
    expect(card.mixedUnits).toBe(true);
    expect(metricValue(card, "overdueQty")).toBeNull();
    expect(card.chartType).toBe("table");
    expect(card.conclusion).toContain("未合并合计");
  });
});

describe("answerCardFromApplicationRun · 生产 RATIO_AGGREGATE", () => {
  it("110/150 = 73.33%（合计÷合计，服务端值）", () => {
    const card = answerCardFromApplicationRun(V152_RUN_CARDS.production);
    if (!card) throw new Error("应生成卡片");
    expect(card.state).toBe("READY");
    expect(metricValue(card, "plannedQty")).toBe(150);
    expect(metricValue(card, "completedQty")).toBe(110);
    expect(metricValue(card, "completionRate")).toBe(73.33);
    expect(card.conclusion).toContain("73.33%");
  });

  it("零总计划 ⇒ EMPTY（达成率显示 null，不是 0%）", () => {
    const card = answerCardFromApplicationRun(V152_RUN_CARDS.productionZero);
    if (!card) throw new Error("应生成卡片");
    expect(card.state).toBe("EMPTY");
    expect(card.reason).toBe("ZERO_TOTAL_PLAN");
    expect(metricValue(card, "completionRate")).toBeNull();
  });
});

describe("answerCardFromApplicationRun · 授权范围与降级", () => {
  it("缺少服务端授权范围 ⇒ UNAVAILABLE / SCOPE_MISSING（不展示数据）", () => {
    const card = answerCardFromApplicationRun(V152_RUN_CARDS.procurementScopeMissing);
    if (!card) throw new Error("应生成卡片");
    expect(card.state).toBe("UNAVAILABLE");
    expect(card.reason).toBe("SCOPE_MISSING");
    expect(card.degraded).toBe(true);
    expect(card.rows).toEqual([]);
    expect(card.metrics).toEqual([]);
  });

  it("行/请求组织超出授权范围 ⇒ SCOPE_VIOLATION 全隐藏（行/合计/引用都不泄露）", () => {
    const card = answerCardFromApplicationRun(V152_RUN_CARDS.procurementScopeViolation);
    if (!card) throw new Error("应生成卡片");
    expect(card.state).toBe("UNAVAILABLE");
    expect(card.reason).toBe("SCOPE_VIOLATION");
    expect(card.rows).toEqual([]);
    expect(card.metrics).toEqual([]);
    expect(card.evidence).toEqual([]);
    expect(JSON.stringify(card)).not.toContain("PO01");
    expect(JSON.stringify(card)).not.toContain("80");
  });

  it("服务端授权组织为空 ⇒ EMPTY / NO_AUTHORIZED_SCOPE，不回落默认组织", () => {
    const card = answerCardFromApplicationRun(V152_RUN_CARDS.procurementNoOrg);
    if (!card) throw new Error("应生成卡片");
    expect(card.state).toBe("EMPTY");
    expect(card.reason).toBe("NO_AUTHORIZED_SCOPE");
    expect(card.rows).toEqual([]);
    expect(card.scope.organizationCodes).toEqual([]);
  });

  it("服务端降级原因 + 模型不可用 ⇒ degraded 显式标记", () => {
    const card = answerCardFromApplicationRun(V152_RUN_CARDS.procurementDegradedLlm);
    if (!card) throw new Error("应生成卡片");
    expect(card.degraded).toBe(true);
    expect(card.degradationReasons).toContain("SOURCE_STALE");
    expect(card.degradationReasons).toContain("LLM_UNAVAILABLE");
    // 数据仍在（服务端已给），但不冒充成功。
    expect(card.metrics.length).toBeGreaterThan(0);
  });

  it("运行失败 ⇒ UNAVAILABLE（不展示结果）", () => {
    const card = answerCardFromApplicationRun(V152_RUN_CARDS.runFailed);
    if (!card) throw new Error("应生成卡片");
    expect(card.state).toBe("UNAVAILABLE");
    expect(card.reason).toBe("RUN_FAILED");
    expect(card.degraded).toBe(true);
  });

  it("非对象 / 未识别 kind ⇒ null 或显式 UNAVAILABLE", () => {
    expect(answerCardFromApplicationRun(null)).toBeNull();
    const card = answerCardFromApplicationRun({
      runId: "r",
      executionId: "e",
      status: "SUCCEEDED",
      result: { kind: "SOMETHING_NEW", organizationCodes: ["A"] },
    });
    expect(card?.state).toBe("UNAVAILABLE");
    expect(card?.reason).toBe("UNSUPPORTED_RESULT_KIND");
  });
});

describe("answerCardFromChatMessage · 来源优先级与旧消息降级", () => {
  it("旧纯文本消息返回 null（保持可读、不套空卡）", () => {
    expect(answerCardFromChatMessage({ content: "旧版纯文本" })).toBeNull();
  });

  it("旧字段消息（有引用/执行号但无真实运行字段）显式降级", () => {
    const card = answerCardFromChatMessage({
      content: "旧审批答复",
      citations: [
        {
          id: 3,
          document_id: "doc-3",
          document_name: "采购管理制度.pdf",
          pageNumber: 2,
          sectionName: "第二条",
          versionId: 7,
        },
      ],
      executionId: "exec-legacy-1",
    });
    if (!card) throw new Error("应生成卡片");
    expect(card.degraded).toBe(true);
    expect(card.degradationReasons).toContain("REAL_RUN_FIELDS_MISSING");
    expect(card.evidence[0].versionId).toBe(7);
    expect(card.executionId).toBe("exec-legacy-1");
  });

  it("answerCard 优先于 applicationRun 与旧字段", () => {
    const card = answerCardFromChatMessage({
      content: "任意",
      answerCard: V152_CANONICAL_CARD,
      applicationRun: V152_RUN_CARDS.procurementAB,
      executionId: "exec-fallback",
    });
    if (!card) throw new Error("应生成卡片");
    expect(card.protocolVersion).toBe("chat01-card/v2");
    expect(metricValue(card, "overdueQty")).toBe(60);
    expect(card.executionId).toBe("exec-proc-a-001");
  });

  it("缺 answerCard 时消费 applicationRun（并用消息 executionId 兜底）", () => {
    const card = answerCardFromChatMessage({
      content: "截至 12 月 14 日逾期未交多少件",
      applicationRun: { ...V152_RUN_CARDS.procurementA, executionId: undefined },
      executionId: "exec-message-fallback",
    });
    if (!card) throw new Error("应生成卡片");
    expect(metricValue(card, "overdueQty")).toBe(60);
    expect(card.executionId).toBe("exec-message-fallback");
    expect(card.runId).toBe("run-proc-a-001");
  });
});

describe("normalizeAnswerCard · 协议字段默认值", () => {
  it("旧样本缺新字段 ⇒ protocolVersion v1 / degraded false / runId null", () => {
    const card = cardOf({ state: "READY", metrics: [], rows: [], total: 0 });
    expect(card.protocolVersion).toBe("chat01-card/v1");
    expect(card.degraded).toBe(false);
    expect(card.degradationReasons).toEqual([]);
    expect(card.runId).toBeNull();
  });

  it("degradationReasons 别名 degradedReasons 也收窄", () => {
    const card = cardOf({
      state: "READY",
      metrics: [],
      rows: [],
      degraded: true,
      degradedReasons: ["X"],
    });
    expect(card.degraded).toBe(true);
    expect(card.degradationReasons).toEqual(["X"]);
  });
});
