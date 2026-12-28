/** ONT-08 · 建模候选的**中文解释**（目标键 / 来源 / 适用范围）+ 界面呈现。
 *
 * 背景（2026-12-26 用户反馈「英文太多，一般用户看不懂」）：
 * 界面此前直接显示内部标识（`class:PurOrder`、`table`、`scope-abc123`）
 * ⇒ 现在**保留原键**（要能反查）但**旁边必须给中文解释**。
 *
 * 形态：纯函数**直接调用** + 面板渲染（只 mock 底层 `api/client`
 * ⇒ `api/ontologyModeling.ts` 的真实现**确实被执行**，覆盖率不掉）。
 */
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import { I18nextProvider } from "react-i18next";
import { describe, expect, it, vi, beforeEach } from "vitest";
import i18n from "../i18n/i18n";
import ModelingPanel from "../pages/discovery/ModelingPanel";
import {
  buildScopeOptionLabel,
  describeSourceCoordinate,
  errorHintFor,
  eventActionLabel,
  explainTargetKey,
  sourceKindLabel,
} from "../pages/discovery/modelingLabels";

const httpMock = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
}));
vi.mock("../api/client", () => ({ httpClient: httpMock }));

/** 面板里用的翻译函数（与 `useTranslation` 同签名）。 */
const t = (key: string, vars?: Record<string, string | number | boolean>): string => {
  const value = i18n.t(key, vars ?? {}) as unknown;
  return typeof value === "string" ? value : key;
};

const RUN = {
  id: 1,
  scopeKey: "scope-abc123",
  status: "SUCCEEDED",
  sourceIds: [1],
  tableNames: ["T_PO"],
  documentIds: [],
  modelVersion: "fake-model",
  promptVersion: "v1",
  promptTokens: 10,
  completionTokens: 5,
  cost: 0.01,
  elapsedMs: 42,
  errorDetail: null,
  createdBy: "admin",
  createdTime: "2026-12-24T09:00:00Z",
};

const CANDIDATE = {
  id: 7,
  runId: 1,
  scopeKey: "scope-abc123",
  candidateType: "OBJECT" as const,
  targetKey: "class:PurOrder",
  payload: { className: "PurOrder" },
  reason: "T_PO 是采购订单主表",
  sourceRefs: [{ kind: "table", tableName: "T_PO" }],
  conflicts: [],
  similarObjects: [{ objectKey: "class:PurOrderOld", name: "旧订单" }],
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

const BASELINE = {
  truthVersion: "proc-truth-v1",
  scopeNote: "采购三表真值",
  byType: [],
  totalRecommended: 1,
  totalCorrect: 1,
  totalMissed: 2,
  totalFalsePositive: 0,
  decided: 0,
  adopted: 0,
  adoptionRate: null,
  elapsedMs: 42,
};

function renderPanel() {
  return render(
    <I18nextProvider i18n={i18n}>
      <ConfigProvider locale={zhCN}>
        <ModelingPanel />
      </ConfigProvider>
    </I18nextProvider>,
  );
}

describe("pages/discovery/modelingLabels · 目标键中文解释", () => {
  it("class: 前缀 ⇒ 「本体类」，并保留原键", () => {
    expect(explainTargetKey("class:PurOrder", t)).toEqual({
      kindLabel: "本体类",
      detail: "PurOrder",
      raw: "class:PurOrder",
    });
  });

  it("property: 前缀 ⇒ 「属性」", () => {
    const explained = explainTargetKey(
      "property:CostReduceMonthly.COST_REDUCE_AMT",
      t,
    );
    expect(explained.kindLabel).toBe("属性");
    expect(explained.detail).toBe("CostReduceMonthly.COST_REDUCE_AMT");
  });

  it("relation: 三元组 ⇒ 「关系」+ 起点 → 终点", () => {
    const explained = explainTargetKey("relation:PurOrder#CONTAINS#OrderLine", t);
    expect(explained.kindLabel).toBe("关系");
    expect(explained.detail).toBe("PurOrder → OrderLine");
    expect(explained.raw).toBe("relation:PurOrder#CONTAINS#OrderLine");
  });

  it.each([
    ["term:成本降低金额", "术语", "成本降低金额"],
    ["rule:RULE-001", "规则", "RULE-001"],
    ["description:采购流程", "业务说明", "采购流程"],
    ["metric:PROCUREMENT_OVERDUE_LINES", "指标", "PROCUREMENT_OVERDUE_LINES"],
  ])("%s ⇒ 「%s」", (key, kindLabel, detail) => {
    const explained = explainTargetKey(key, t);
    expect(explained.kindLabel).toBe(kindLabel);
    expect(explained.detail).toBe(detail);
  });

  it("未知前缀 / 无前缀 ⇒ 回退「其他」，不抛错也不丢原键", () => {
    expect(explainTargetKey("foo:bar", t)).toEqual({
      kindLabel: "其他",
      detail: "bar",
      raw: "foo:bar",
    });
    expect(explainTargetKey("PurOrder", t)).toEqual({
      kindLabel: "其他",
      detail: "PurOrder",
      raw: "PurOrder",
    });
    expect(explainTargetKey("", t)).toEqual({
      kindLabel: "其他",
      detail: "",
      raw: "",
    });
  });
});

describe("pages/discovery/modelingLabels · 来源类别中文映射", () => {
  it.each([
    ["table", "表"],
    ["column", "列"],
    ["document", "文档"],
  ])("%s ⇒ %s", (kind, expected) => {
    expect(sourceKindLabel(kind, t)).toBe(expected);
  });

  it("未知类别回退原值（不吞信息）", () => {
    expect(sourceKindLabel("view", t)).toBe("view");
  });

  it("没有类别 ⇒ 回退「来源」", () => {
    expect(sourceKindLabel("", t)).toBe("来源");
    expect(sourceKindLabel(undefined, t)).toBe("来源");
  });

  it("来源坐标只带位置，不含原文", () => {
    expect(
      describeSourceCoordinate({ kind: "column", tableName: "T_PO", columnName: "QTY" }),
    ).toBe("T_PO.QTY");
    expect(
      describeSourceCoordinate({ kind: "document", documentId: "DOC-1", documentVersion: "v1" }),
    ).toBe("DOC-1@v1");
    expect(describeSourceCoordinate({ kind: "table" })).toBe("");
    expect(describeSourceCoordinate(undefined)).toBe("");
  });
});

describe("pages/discovery/modelingLabels · 适用范围可读描述", () => {
  it("表 / 文档数取自运行记录 ⇒ 「#3 · 2 张表 · 1 个文档 · 已完成」", () => {
    const label = buildScopeOptionLabel(
      {
        ...RUN,
        id: 3,
        tableNames: ["T_PO", "T_PO_ITEM"],
        documentIds: ["DOC-1"],
      },
      t,
    );
    expect(label).toBe("#3 · 2 张表 · 1 个文档 · 已完成");
  });

  it("拿不到表 / 文档 ⇒ 回退「范围 #3」", () => {
    const label = buildScopeOptionLabel(
      { ...RUN, id: 3, tableNames: [], documentIds: [] },
      t,
    );
    expect(label).toBe("范围 #3 · 已完成");
  });

  it("运行状态未知 ⇒ 回退原状态码（不丢信息）", () => {
    const label = buildScopeOptionLabel(
      { ...RUN, id: 4, status: "WEIRD", tableNames: ["T_PO"] },
      t,
    );
    expect(label).toBe("#4 · 1 张表 · WEIRD");
  });

  it("处置流水动作 ⇒ 中文名（未知动作回退原值）", () => {
    expect(eventActionLabel("REJECTED", t)).toBe("已驳回");
    expect(eventActionLabel("SOMETHING", t)).toBe("SOMETHING");
  });
});

describe("pages/discovery/modelingLabels · 错误提示可操作", () => {
  it("已知错误码 ⇒ 中文「怎么办」", () => {
    // ⚠️ 措辞**不归因到具体原因**：`ONT08_EDIT_NOT_DRAFTABLE` 在后端被**多种原因**复用
    // （候选无效 / 缺 className / 引用的类不存在 / 术语缺映射 …）⇒ 只说「落不了草稿 + 怎么办」。
    expect(errorHintFor("ONT08_EDIT_NOT_DRAFTABLE", 409, t)).toContain(
      "这条候选现在落不了草稿",
    );
    expect(errorHintFor("ONT08_EDIT_NOT_DRAFTABLE", 409, t)).toContain(
      "「合并」或「驳回」",
    );
    expect(errorHintFor("ONT08_CANDIDATE_NOT_PENDING", 409, t)).toContain(
      "已经有结论了",
    );
  });

  it("无业务码时按状态码兜底（403 / 409）", () => {
    expect(errorHintFor(undefined, 403, t)).toContain("只对管理员开放");
    expect(errorHintFor(undefined, 409, t)).toContain("刷新后重试");
  });

  it("未知错误码 + 409 ⇒ 走通用「刷新重试」提示（仍不编造原因）", () => {
    expect(errorHintFor("SOMETHING_ELSE", 409, t)).toContain("刷新后重试");
  });

  it("未知错误 ⇒ 不编造原因（空提示）", () => {
    expect(errorHintFor("SOMETHING_ELSE", 500, t)).toBe("");
    expect(errorHintFor(undefined, undefined, t)).toBe("");
  });
});

describe("pages/discovery/ModelingPanel · 中文说明呈现", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    httpMock.get.mockImplementation(async (url: string) => {
      if (url === "/ontology-modeling/runs") return { data: [RUN] };
      if (url === "/ontology-modeling/candidates") return { data: [CANDIDATE] };
      if (url === "/ontology-modeling/baseline") return { data: BASELINE };
      if (url === "/ontology-discovery/sources") {
        return { data: { rows: [{ id: 2, name: "THBI Oracle" }], total: 1 } };
      }
      return { data: [] };
    });
    httpMock.post.mockResolvedValue({
      data: { candidateId: 7, status: "ACCEPTED", draftRef: "ont08-7", note: null },
    });
  });

  it("目标键 / 来源 / 相似对象 都给中文解释（且保留原键）", async () => {
    renderPanel();

    await waitFor(() => {
      expect(screen.getByText("class:PurOrder")).toBeTruthy();
    });
    // 目标键：中文解释 + 原始标识
    expect(screen.getByText("本体类 PurOrder")).toBeTruthy();
    // 来源：类别中文 + 坐标
    expect(screen.getByText("表")).toBeTruthy();
    expect(screen.getByText("T_PO")).toBeTruthy();
    // 相似对象：同样给中文解释
    expect(screen.getByText("本体类 PurOrderOld")).toBeTruthy();
    expect(screen.getByText(/旧订单/)).toBeTruthy();
  });

  it("适用范围下拉不再显示内部键（scope-abc123）", async () => {
    renderPanel();

    await waitFor(() => {
      expect(document.querySelector(".ant-select-selection-item")).toBeTruthy();
    });
    const selected = document.querySelector(".ant-select-selection-item");
    expect(selected?.textContent).toContain("1 张表");
    expect(selected?.textContent).not.toContain("scope-abc123");
  });

  it("「只生成草稿」默认可见；三步工作流收进「使用帮助」", async () => {
    renderPanel();

    await waitFor(() => {
      expect(screen.getByText("接受候选只生成草稿，不改生效本体")).toBeTruthy();
    });
    // 长篇三步教程默认收起
    expect(
      screen.queryByText("这个页签是干什么的：让模型先提「建模候选」，人来把关"),
    ).toBeNull();
    fireEvent.click(screen.getByTestId("ui02-modeling-help-trigger"));
    const help = await screen.findByTestId("ui02-modeling-help-content");
    expect(
      within(help).getByText("这个页签是干什么的：让模型先提「建模候选」，人来把关"),
    ).toBeTruthy();
    expect(within(help).getByText(/第 1 步 · 发起建模/)).toBeTruthy();
    expect(within(help).getByText(/第 2 步 · 逐条处置/)).toBeTruthy();
    expect(within(help).getByText(/第 3 步 · 去画布发布/)).toBeTruthy();
  });

  it("效果基线补一句自评说明", async () => {
    renderPanel();

    await waitFor(() => {
      expect(screen.getByText(/模型这次「提得准不准」的自评/)).toBeTruthy();
    });
  });

  it("展开行 ⇒ 候选载荷旁有中文说明（JSON 原样保留）", async () => {
    const { container } = renderPanel();
    await waitFor(() => expect(screen.getByText("class:PurOrder")).toBeTruthy());

    const expandIcon = container.querySelector(".ant-table-row-expand-icon");
    expect(expandIcon).toBeTruthy();
    fireEvent.click(expandIcon as Element);

    expect(await screen.findByText(/这是模型产出的原始 JSON/)).toBeTruthy();
    expect(screen.getByText(/"className": "PurOrder"/)).toBeTruthy();
  });

  it("冲突：中文说明在前、冲突码作参考保留", async () => {
    httpMock.get.mockImplementation(async (url: string) => {
      if (url === "/ontology-modeling/runs") return { data: [RUN] };
      if (url === "/ontology-modeling/candidates") {
        return {
          data: [
            {
              ...CANDIDATE,
              conflicts: [{ code: "SIMILAR_EXISTS", message: "同名类可能已存在" }],
            },
          ],
        };
      }
      if (url === "/ontology-modeling/baseline") return { data: BASELINE };
      return { data: [] };
    });

    renderPanel();

    await waitFor(() => {
      expect(screen.getByText("同名类可能已存在")).toBeTruthy();
    });
    expect(screen.getByText("SIMILAR_EXISTS")).toBeTruthy();
  });

  it("八列表头都有「这一列是什么」的说明入口", async () => {
    const { container } = renderPanel();
    await waitFor(() => expect(screen.getByText("class:PurOrder")).toBeTruthy());

    const hints = container.querySelectorAll(
      ".ant-table-thead .anticon-question-circle",
    );
    expect(hints.length).toBe(8);
  });

  it("处置动作有中文说明（悬停可见）", async () => {
    renderPanel();
    await waitFor(() => expect(screen.getByText("class:PurOrder")).toBeTruthy());

    const mergeLink = screen.getByText("合并");
    fireEvent.mouseEnter(mergeLink);
    fireEvent.mouseOver(mergeLink);

    expect(
      await screen.findByText("合并：并入已有的目标键，不新增对象。"),
    ).toBeTruthy();
  });

  it("输入项标注了「归属哪一块」（用户知道自己填的是什么）", async () => {
    renderPanel();
    await waitFor(() => expect(screen.getByText("class:PurOrder")).toBeTruthy());

    // 适用范围（选择）
    expect(
      screen.getByText(/选择 · 决定这次看哪一次建模提出的候选/),
    ).toBeTruthy();
    // 处置弹窗里的备注（处置记录）
    fireEvent.click(screen.getByText("驳回"));
    await waitFor(() => {
      expect(
        screen.getByText(/处置记录 · 会写进处置流水，可回查/),
      ).toBeTruthy();
    });
  });

  it("处置弹窗里「并入目标键」「载荷补丁」也标了归属", async () => {
    renderPanel();
    await waitFor(() => expect(screen.getByText("class:PurOrder")).toBeTruthy());

    fireEvent.click(screen.getByText("合并"));
    await waitFor(() => {
      expect(screen.getByText(/本体 · 并入已有对象，不新增对象/)).toBeTruthy();
    });
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: /取\s*消/ }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());

    fireEvent.click(screen.getByText("修改"));
    await waitFor(() => {
      expect(
        screen.getByText(/草稿内容 · 只改这份草稿，不改生效本体/),
      ).toBeTruthy();
    });
  });

  it("「发起建模」弹窗里的发现源 / 指定表也标了归属", async () => {
    renderPanel();

    const startButton = await screen.findByTestId("ontology-modeling-start");
    fireEvent.click(startButton);

    await waitFor(() => {
      expect(screen.getByText(/数据 · 决定读哪个库、哪批文档/)).toBeTruthy();
    });
    expect(screen.getByText(/数据 · 留空 = 你有权访问的全部表/)).toBeTruthy();
    expect(screen.getByText(/数据 · 留空 = 不读取任何文档/)).toBeTruthy();
  });

  it("载荷形状不对（不是数组）⇒ 退化成空列表，不整页白屏", async () => {
    httpMock.get.mockImplementation(async (url: string) => {
      if (url === "/ontology-modeling/runs") return { data: { not: "an array" } };
      if (url === "/ontology-modeling/candidates") return { data: { not: "an array" } };
      if (url === "/ontology-modeling/baseline") return { data: BASELINE };
      if (url === "/ontology-discovery/sources") {
        return { data: { rows: [], total: 0 } };
      }
      return { data: [] };
    });

    renderPanel();

    // 页面仍在渲染（没有因 `.map` 抛错而白屏）
    await waitFor(() => {
      expect(screen.getByText("接受候选只生成草稿，不改生效本体")).toBeTruthy();
    });
    // 候选表（空列表）也照常渲染 ⇒ 没有白屏
    expect(screen.getByText("建模候选")).toBeTruthy();
  });

  it("效果基线卡片标题说人话（不是「固定真值」这种内部说法）", async () => {
    renderPanel();

    await waitFor(() => {
      expect(
        screen.getByText("效果基线（模型这次提得准不准）"),
      ).toBeTruthy();
    });
  });

  it("处置失败 ⇒ 回显原码 + 中文「你该怎么办」", async () => {
    httpMock.post.mockRejectedValueOnce(
      Object.assign(new Error("ONT08_EDIT_NOT_DRAFTABLE"), {
        code: "ONT08_EDIT_NOT_DRAFTABLE",
        status: 409,
      }),
    );
    renderPanel();
    await waitFor(() => expect(screen.getByText("class:PurOrder")).toBeTruthy());

    fireEvent.click(screen.getByText("驳回"));
    const okButton = await screen.findByRole("button", { name: /确\s*定/ });
    fireEvent.click(okButton);

    expect(
      await screen.findByText(/这条候选现在落不了草稿.*「合并」或「驳回」/),
    ).toBeTruthy();
  });
});
