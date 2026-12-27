/** V1.5.2 R13 · RULE 候选转业务规则草稿（前端）。

 * 覆盖：
 * - 直接 import 真实现 `api/businessRules.ts`（只 mock 底层 httpClient）⇒ 专用端点与契约；
 * - 候选详情专用动作「转业务规则草稿」：前置禁用 + 说明 + 成功后映射版本/状态/引用 + 刷新；
 * - 缺定义 / 非法定义 ⇒ 禁用 + 「重新发起建模」入口（带范围预填）；
 * - 失败保留输入 / 忙态 / 切换候选取消迟到响应；
 * - 规则错误码中文「怎么办」 + 双语键集对等。
 */

import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ConfigProvider, message } from "antd";
import zhCNLocale from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { beforeEach, describe, expect, it, vi } from "vitest";
import i18n from "../i18n/i18n";
import { enUS, zhCN } from "../i18n";
import ModelingPanel from "../pages/discovery/ModelingPanel";
import {
  errorHintFor,
  type Translate,
} from "../pages/discovery/modelingLabels";
import {
  inspectRuleDefinition,
  parseRuleDraftRef,
  ruleConvertBlock,
  ruleStatusLabel,
} from "../pages/discovery/ruleCandidate";
import { createBusinessRuleFromCandidate } from "../api/businessRules";

const httpMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
}));
vi.mock("../api/client", () => ({ httpClient: httpMock }));

const t = (key: string, vars?: Record<string, string | number | boolean>): string => {
  const value = i18n.t(key, vars ?? {}) as unknown;
  return typeof value === "string" ? value : key;
};
const translate: Translate = (key, vars) => t(key, vars);

const RUN = {
  id: 1,
  scopeKey: "scope-r13",
  status: "SUCCEEDED",
  sourceIds: [1],
  tableNames: ["T_PO"],
  documentIds: ["DOC-1"],
  modelVersion: "fake-model",
  promptVersion: "ont08-modeling-v4",
  promptTokens: 10,
  completionTokens: 5,
  cost: 0.01,
  elapsedMs: 42,
  errorDetail: null,
  createdBy: "admin",
  createdTime: "2026-12-27T09:00:00Z",
};

const BASELINE = {
  truthVersion: "proc-truth-v1",
  scopeNote: "采购三表真值",
  byType: [],
  totalRecommended: 0,
  totalCorrect: 0,
  totalMissed: 0,
  totalFalsePositive: 0,
  decided: 0,
  adopted: 0,
  adoptionRate: null,
  elapsedMs: 42,
};

const BASE_CANDIDATE = {
  runId: 1,
  scopeKey: "scope-r13",
  payload: {} as Record<string, unknown>,
  reason: "模型提出的候选",
  sourceRefs: [{ kind: "table", tableName: "T_PO" }],
  conflicts: [],
  similarObjects: [],
  confidence: 0.8,
  status: "PROPOSED" as const,
  invalidReason: null,
  decisionNote: null,
  decidedBy: null,
  decidedTime: null,
  draftRef: null,
  mergedInto: null,
  revisionCount: 1,
};

function ruleCandidate(overrides: Record<string, unknown> = {}) {
  return {
    ...BASE_CANDIDATE,
    id: 16,
    candidateType: "RULE" as const,
    targetKey: "rule:R13_DEMO",
    payload: {
      ruleCode: "R13_DEMO",
      ruleName: "采购订单行判定",
      domain: "procurement",
      definition: { code: "R13_DEMO", name: "采购订单行判定", domain: "procurement", rows: [] },
    },
    ...overrides,
  };
}

const CONVERT_RESPONSE = {
  protocolVersion: "v152-rule01/1.0",
  candidateId: 16,
  draftRef: "rule:R13_DEMO@1",
  rule: {
    code: "R13_DEMO",
    version: 1,
    name: "采购订单行判定",
    domain: "procurement",
    status: "DRAFT",
  },
};

function mockGets(candidatesData: unknown[]) {
  httpMock.get.mockImplementation(async (url: string) => {
    if (url === "/ontology-modeling/runs") return { data: [RUN] };
    if (url === "/ontology-modeling/candidates") return { data: candidatesData };
    if (url === "/ontology-modeling/baseline") return { data: BASELINE };
    if (url === "/ontology-discovery/sources") {
      return { data: { rows: [{ id: 1, name: "THBI Oracle" }], total: 1 } };
    }
    return { data: [] };
  });
}

function renderPanel() {
  return render(
    <I18nextProvider i18n={i18n}>
      <ConfigProvider locale={zhCNLocale}>
        <ModelingPanel />
      </ConfigProvider>
    </I18nextProvider>,
  );
}

async function expandFirstRow(container: HTMLElement) {
  const icon = container.querySelector(".ant-table-row-expand-icon");
  expect(icon).toBeTruthy();
  fireEvent.click(icon as Element);
}

async function confirmRuleModal() {
  const dialog = await screen.findByRole("dialog");
  const ok = within(dialog).getByRole("button", { name: /转业务规则草稿/ });
  fireEvent.click(ok);
}

describe("api/businessRules · 转业务规则草稿请求层（真实现）", () => {
  beforeEach(() => vi.clearAllMocks());

  it("POST /business-rules/from-candidate/{id}，带 silentErrors 并回传 201 契约", async () => {
    httpMock.post.mockResolvedValueOnce({ data: CONVERT_RESPONSE });
    const result = await createBusinessRuleFromCandidate(16);
    expect(httpMock.post).toHaveBeenCalledWith(
      "/business-rules/from-candidate/16",
      {},
      { silentErrors: true },
    );
    expect(result.draftRef).toBe("rule:R13_DEMO@1");
    expect(result.rule.status).toBe("DRAFT");
  });
});

describe("pages/discovery/ruleCandidate · 纯判定", () => {
  it("inspectRuleDefinition：对象合法 / 缺失 / 非法", () => {
    expect(inspectRuleDefinition({ definition: { code: "X" } })).toBe("ok");
    expect(inspectRuleDefinition({ definition: '{"code":"X"}' })).toBe("ok");
    expect(inspectRuleDefinition({})).toBe("missing");
    expect(inspectRuleDefinition({ definition: "" })).toBe("missing");
    expect(inspectRuleDefinition({ definition: "自然语言句子" })).toBe("invalid");
    expect(inspectRuleDefinition({ definition: [] })).toBe("invalid");
  });

  it("ruleConvertBlock 覆盖后端拒绝前提（类型 / 状态 / 来源 / 定义）", () => {
    expect(ruleConvertBlock(ruleCandidate() as never)).toBeNull();
    expect(
      ruleConvertBlock(ruleCandidate({ candidateType: "OBJECT" }) as never),
    ).toBe("notRule");
    expect(ruleConvertBlock(ruleCandidate({ status: "REJECTED" }) as never)).toBe(
      "decided",
    );
    expect(ruleConvertBlock(ruleCandidate({ sourceRefs: [] }) as never)).toBe(
      "noSource",
    );
    expect(ruleConvertBlock(ruleCandidate({ payload: {} }) as never)).toBe(
      "definitionMissing",
    );
    expect(
      ruleConvertBlock(
        ruleCandidate({ payload: { definition: "自然语言句子" } }) as never,
      ),
    ).toBe("definitionInvalid");
  });

  it("parseRuleDraftRef / ruleStatusLabel", () => {
    expect(parseRuleDraftRef("rule:R13_DEMO@2")).toEqual({
      code: "R13_DEMO",
      version: 2,
    });
    expect(parseRuleDraftRef("ont08-16")).toBeNull();
    expect(parseRuleDraftRef("rule:BAD")).toBeNull();
    expect(ruleStatusLabel("DRAFT", translate)).toBe("草稿");
    expect(ruleStatusLabel("WEIRD", translate)).toBe("WEIRD");
  });

  it("规则错误码都有中文「怎么办」（不裸露内部信息）", () => {
    for (const code of [
      "RULE_REVIEW_CANDIDATE_NOT_FOUND",
      "RULE_REVIEW_CANDIDATE_NOT_RULE",
      "RULE_REVIEW_CANDIDATE_NOT_PENDING",
      "RULE_REVIEW_SOURCE_REQUIRED",
      "RULE_REVIEW_DEFINITION_MISSING",
      "RULE_REVIEW_DEFINITION_INVALID",
      "RULE_REVIEW_CODE_MISMATCH",
      "RULE_REVIEW_CODE_TOO_LONG",
      "RULE_REVIEW_DRAFT_EXISTS",
    ]) {
      const hint = errorHintFor(code, 422, translate);
      expect(hint).toBeTruthy();
      expect(hint).not.toBe(code);
    }
  });
});

describe("pages/discovery/ModelingPanel · RULE 转业务规则草稿", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockGets([ruleCandidate()]);
    httpMock.post.mockResolvedValue({ data: CONVERT_RESPONSE });
  });

  it("详情里点「转业务规则草稿」⇒ 走专用端点并映射版本 / 状态 / 引用；不写本体不发布", async () => {
    const { container } = renderPanel();
    await waitFor(() => expect(screen.getByText("rule:R13_DEMO")).toBeTruthy());

    // 普通接受 / 修改仍禁用，提示改为引导专用动作。
    const accepts = screen.getAllByText("接受");
    const modifies = screen.getAllByText("修改");
    expect(accepts[0].getAttribute("aria-disabled")).toBe("true");
    expect(modifies[0].getAttribute("aria-disabled")).toBe("true");
    fireEvent.mouseEnter(accepts[0]);
    fireEvent.mouseOver(accepts[0]);
    expect(
      await screen.findByText(/转业务规则草稿/),
    ).toBeTruthy();

    await expandFirstRow(container);
    const convert = screen.getByTestId("ontology-modeling-convert-rule");
    expect((convert as HTMLButtonElement).disabled).toBe(false);
    fireEvent.click(convert);

    const dialog = await screen.findByRole("dialog");
    expect(
      within(dialog).getByText("只生成规则草稿，生效版不变；不会自动审批或发布。"),
    ).toBeTruthy();
    await confirmRuleModal();

    await waitFor(() =>
      expect(httpMock.post).toHaveBeenCalledWith(
        "/business-rules/from-candidate/16",
        {},
        { silentErrors: true },
      ),
    );
    const alert = await screen.findByTestId("ontology-modeling-rule-draft-created");
    expect(alert.textContent).toContain("规则 R13_DEMO 第 1 版（草稿）");
    expect(alert.textContent).toContain("rule:R13_DEMO@1");
    expect(alert.textContent).toContain("候选 #16");
    expect(alert.textContent).toContain("不会自动审批或发布");
    // 只调专用端点；不调普通 accept / modify / 发布。
    const postedUrls = httpMock.post.mock.calls.map((call) => String(call[0]));
    expect(postedUrls).toEqual(["/business-rules/from-candidate/16"]);
    expect(postedUrls.some((url) => url.includes("publish"))).toBe(false);
  });

  it("转换后刷新候选：已接受 + 规则草稿引用可定位（不是本体草稿页）", async () => {
    let converted = false;
    mockGets([ruleCandidate()]);
    httpMock.get.mockImplementation(async (url: string) => {
      if (url === "/ontology-modeling/runs") return { data: [RUN] };
      if (url === "/ontology-modeling/candidates") {
        return {
          data: [
            converted
              ? ruleCandidate({
                  status: "ACCEPTED",
                  draftRef: "rule:R13_DEMO@1",
                  decidedBy: "admin",
                })
              : ruleCandidate(),
          ],
        };
      }
      if (url === "/ontology-modeling/baseline") return { data: BASELINE };
      return { data: [] };
    });
    httpMock.post.mockImplementation(async () => {
      converted = true;
      return { data: CONVERT_RESPONSE };
    });

    const { container } = renderPanel();
    await waitFor(() => expect(screen.getByText("rule:R13_DEMO")).toBeTruthy());
    await expandFirstRow(container);
    fireEvent.click(screen.getByTestId("ontology-modeling-convert-rule"));
    await confirmRuleModal();

    await waitFor(() => expect(screen.getByText("已接受")).toBeTruthy());
    // 刷新后定位原候选与规则草稿引用（不出现「前往草稿管理」本体链接）。
    expect(screen.getAllByText(/rule:R13_DEMO@1/).length).toBeGreaterThan(0);
    expect(
      screen.getByTestId("ontology-modeling-rule-draft-ref").textContent,
    ).toContain("规则 R13_DEMO 第 1 版（草稿）");
    expect(screen.queryByTestId("ontology-modeling-draft-created")).toBeNull();
    expect(
      screen.queryByTestId("ontology-modeling-open-draft-management"),
    ).toBeNull();
  });

  it("缺失 / 非法定义 ⇒ 转草稿禁用 + 写明原因 + 「重新发起建模」预填范围", async () => {
    mockGets([ruleCandidate({ payload: { ruleCode: "R13_NO_DEF" } })]);
    const { container } = renderPanel();
    await waitFor(() => expect(screen.getByText("rule:R13_DEMO")).toBeTruthy());
    await expandFirstRow(container);

    const convert = screen.getByTestId("ontology-modeling-convert-rule");
    expect((convert as HTMLButtonElement).disabled).toBe(true);
    expect(
      screen.getByTestId("ontology-modeling-rule-convert-hint").textContent,
    ).toContain("规则定义缺失");
    expect(
      screen.getByTestId("ontology-modeling-rule-convert-hint").textContent,
    ).toContain("重新发起建模");

    fireEvent.click(screen.getByTestId("ontology-modeling-regenerate-rule"));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("发起一次建模提取")).toBeTruthy();
    await waitFor(() => {
      expect(
        (screen.getByTestId("ontology-modeling-tables") as HTMLInputElement).value,
      ).toBe("T_PO");
    });
    expect(
      (screen.getByTestId("ontology-modeling-documents") as HTMLInputElement).value,
    ).toBe("DOC-1");
  });

  it("已驳回 / 无来源 ⇒ 转草稿禁用", async () => {
    mockGets([ruleCandidate({ status: "REJECTED", id: 20 })]);
    const first = renderPanel();
    await waitFor(() => expect(screen.getByText("rule:R13_DEMO")).toBeTruthy());
    await expandFirstRow(first.container);
    expect(
      (screen.getByTestId("ontology-modeling-convert-rule") as HTMLButtonElement)
        .disabled,
    ).toBe(true);
    expect(
      screen.getByTestId("ontology-modeling-rule-convert-hint").textContent,
    ).toContain("已有结论");
    first.unmount();

    vi.clearAllMocks();
    mockGets([ruleCandidate({ sourceRefs: [], id: 21 })]);
    const second = renderPanel();
    await waitFor(() => expect(screen.getByText("rule:R13_DEMO")).toBeTruthy());
    await expandFirstRow(second.container);
    expect(
      (screen.getByTestId("ontology-modeling-convert-rule") as HTMLButtonElement)
        .disabled,
    ).toBe(true);
    expect(
      screen.getByTestId("ontology-modeling-rule-convert-hint").textContent,
    ).toContain("没有来源");
  });

  it("失败：保留弹窗与输入、回显原码 + 中文「怎么办」", async () => {
    const errorSpy = vi
      .spyOn(message, "error")
      .mockImplementation((() => undefined) as unknown as typeof message.error);
    httpMock.post.mockRejectedValueOnce(
      Object.assign(new Error("候选 payload 缺 definition（决策表定义）"), {
        code: "RULE_REVIEW_DEFINITION_MISSING",
        status: 422,
      }),
    );
    const { container } = renderPanel();
    await waitFor(() => expect(screen.getByText("rule:R13_DEMO")).toBeTruthy());
    await expandFirstRow(container);
    fireEvent.click(screen.getByTestId("ontology-modeling-convert-rule"));
    await confirmRuleModal();

    await waitFor(() =>
      expect(errorSpy).toHaveBeenCalledWith(
        expect.stringContaining("RULE_REVIEW_DEFINITION_MISSING"),
      ),
    );
    expect(String(errorSpy.mock.calls[0][0])).toContain("重新发起建模");
    expect(String(errorSpy.mock.calls[0][0])).toContain(
      "RULE_REVIEW_DEFINITION_MISSING",
    );
    expect(screen.queryByTestId("ontology-modeling-rule-draft-created")).toBeNull();
    expect(screen.getByRole("dialog")).toBeTruthy();
    errorSpy.mockRestore();
  });

  it("非 RULE 处置失败保留备注输入（不串行丢输入）", async () => {
    const objectCandidate = {
      ...BASE_CANDIDATE,
      id: 7,
      candidateType: "OBJECT" as const,
      targetKey: "class:PurOrder",
      payload: { className: "PurOrder" },
    };
    mockGets([objectCandidate]);
    httpMock.post.mockRejectedValueOnce(
      Object.assign(new Error("冲突"), { code: "ONT08_EDIT_NOT_DRAFTABLE", status: 409 }),
    );
    renderPanel();
    await waitFor(() => expect(screen.getByText("class:PurOrder")).toBeTruthy());
    fireEvent.click(screen.getByText("接受"));
    const dialog = await screen.findByRole("dialog");
    const noteBox = within(dialog).getByRole("textbox");
    fireEvent.change(noteBox, { target: { value: "保留这条备注" } });
    fireEvent.click(within(dialog).getByRole("button", { name: /确\s*定/ }));

    await waitFor(() => expect(httpMock.post).toHaveBeenCalled());
    expect(screen.getByRole("dialog")).toBeTruthy();
    expect(
      (within(screen.getByRole("dialog")).getByRole("textbox") as HTMLTextAreaElement)
        .value,
    ).toBe("保留这条备注");
  });

  it("忙态 + 切换候选取消迟到响应", async () => {
    let resolveFirst: ((value: unknown) => void) | undefined;
    mockGets([
      ruleCandidate({ id: 16, targetKey: "rule:R13_A", payload: { ruleCode: "R13_A", definition: {} } }),
      ruleCandidate({ id: 17, targetKey: "rule:R13_B", payload: { ruleCode: "R13_B", definition: {} } }),
    ]);
    httpMock.post.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveFirst = resolve;
        }),
    );
    const { container } = renderPanel();
    await waitFor(() => expect(screen.getByText("rule:R13_A")).toBeTruthy());
    const icons = container.querySelectorAll(".ant-table-row-expand-icon");
    expect(icons.length).toBe(2);
    fireEvent.click(icons[0]);
    fireEvent.click(icons[1]);
    const convertButtons = screen.getAllByTestId("ontology-modeling-convert-rule");
    expect(convertButtons.length).toBe(2);

    fireEvent.click(convertButtons[0]);
    await confirmRuleModal();
    const dialog1 = await screen.findByRole("dialog");
    // 忙态：确认按钮 loading。
    await waitFor(() => {
      const ok = within(dialog1).getByRole("button", { name: /转业务规则草稿/ });
      expect(ok.className).toContain("ant-btn-loading");
    });
    // 取消后切到候选 B（重新取当前 dialog 节点：loading 重渲染后旧引用可能失效）。
    const currentDialog = screen.getByRole("dialog");
    fireEvent.click(within(currentDialog).getByRole("button", { name: /取\s*消/ }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    fireEvent.click(convertButtons[1]);
    const dialog2 = await screen.findByRole("dialog");
    expect(within(dialog2).getByText(/rule:R13_B/)).toBeTruthy();

    // A 的迟到响应到达 ⇒ 必须被丢弃（不关 B 的弹窗、不显示 A 的成功回执）。
    resolveFirst?.({
      data: {
        ...CONVERT_RESPONSE,
        candidateId: 16,
        draftRef: "rule:R13_A@1",
        rule: { ...CONVERT_RESPONSE.rule, code: "R13_A", version: 1 },
      },
    });
    await waitFor(() => {
      expect(screen.getByRole("dialog")).toBeTruthy();
    });
    expect(screen.queryByTestId("ontology-modeling-rule-draft-created")).toBeNull();
    expect(within(screen.getByRole("dialog")).getByText(/rule:R13_B/)).toBeTruthy();
  });
});

describe("ontologyModeling i18n 双语键集", () => {
  it("zh-CN 与 en-US 的 ontologyModeling 键集完全一致且无空值", () => {
    function leafKeys(obj: unknown, prefix = ""): string[] {
      if (obj === null || typeof obj !== "object") return [prefix];
      const out: string[] = [];
      for (const [key, value] of Object.entries(obj as Record<string, unknown>)) {
        const path = prefix ? `${prefix}.${key}` : key;
        if (value !== null && typeof value === "object") {
          out.push(...leafKeys(value, path));
        } else {
          out.push(path);
        }
      }
      return out.sort();
    }
    const zhKeys = leafKeys(zhCN.ontologyModeling, "ontologyModeling");
    const enKeys = leafKeys(enUS.ontologyModeling, "ontologyModeling");
    expect(enKeys).toEqual(zhKeys);
    for (const key of zhKeys) {
      const zhValue = key
        .split(".")
        .reduce<unknown>((acc, part) => (acc as Record<string, unknown>)[part], zhCN);
      const enValue = key
        .split(".")
        .reduce<unknown>((acc, part) => (acc as Record<string, unknown>)[part], enUS);
      expect(typeof zhValue).toBe("string");
      expect(typeof enValue).toBe("string");
      expect((zhValue as string).trim().length).toBeGreaterThan(0);
      expect((enValue as string).trim().length).toBeGreaterThan(0);
    }
  });
});
