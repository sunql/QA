import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Routes, Route } from "react-router-dom";
import { ConfigProvider } from "antd";
import zhCN from "antd/locale/zh_CN";
import ModelConfigPage from "../pages/ModelConfigPage";
import type { ModelConfig } from "../types/modelConfig";

// vi.mock 工厂会被提升到顶部，用 vi.hoisted 保证 mockModel 先初始化
const { mockModel } = vi.hoisted(() => ({
  mockModel: {
    id: 1,
    modelName: "deepseek-chat",
    provider: "openai_compatible_proxy",
    apiEndpoint: "https://api.deepseek.com/v1",
    isActive: true,
    costPer1KInput: 0.0014,
    costPer1KOutput: 0.0028,
    maxInputTokens: 64000,
    weight: 2,
    costThreshold: 1,
    temperature: 0.0,
    capabilityType: "chat" as ModelConfig["capabilityType"],
    createdAt: "2026-08-11T00:00:00Z",
    updatedAt: "2026-08-11T00:00:00Z",
  } as ModelConfig,
}));

const api = vi.hoisted(() => ({
  listModels: vi.fn(),
  createModel: vi.fn(),
  updateModel: vi.fn(),
  deactivateModel: vi.fn(),
  getModelDefaults: vi.fn(),
}));

const mockDefaults = {
  costPer1KInput: 0,
  costPer1KOutput: 0,
  maxInputTokens: 8000,
  weight: 10,
  costThreshold: 0.05,
  isActive: true,
  temperature: undefined,
  disableThinking: false,
  capabilityType: "chat" as const,
};

vi.mock("../api/modelConfig", () => api);

function renderPage() {
  return render(
    <ConfigProvider locale={zhCN}>
      <MemoryRouter initialEntries={["/models"]}>
        <Routes>
          <Route path="/models" element={<ModelConfigPage />} />
        </Routes>
      </MemoryRouter>
    </ConfigProvider>
  );
}

describe("ModelConfigPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.listModels.mockResolvedValue([mockModel]);
    api.getModelDefaults.mockResolvedValue(mockDefaults);
  });

  it("渲染标题与表格，并加载模型列表", async () => {
    renderPage();

    expect(screen.getByText("模型配置管理")).toBeInTheDocument();
    expect(screen.getByText("新增模型")).toBeInTheDocument();

    // 等待异步数据加载后行渲染
    await waitFor(() => {
      expect(screen.getByText("deepseek-chat")).toBeInTheDocument();
      expect(screen.getByText("$0.0014")).toBeInTheDocument();
    });
  });

  it("渲染操作列按钮", async () => {
    renderPage();
    // antd 对无 icon 的两字中文按钮自动插入空格（"编 辑"/"停 用"），用正则容错
    await waitFor(() => {
      expect(screen.getByText(/编\s?辑/)).toBeInTheDocument();
      expect(screen.getByText(/停\s?用/)).toBeInTheDocument();
    });
  });

  it("停用模型为 inactive 时不显示停用按钮", async () => {
    api.listModels.mockResolvedValue([{ ...mockModel, isActive: false }]);
    renderPage();
    await waitFor(() => expect(screen.getByText("deepseek-chat")).toBeInTheDocument());
    // inactive 行仍有编辑按钮，但无停用按钮（状态列的 Tag 显示"停用"不算按钮）
    expect(screen.getByRole("button", { name: /编\s?辑/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /停\s?用/ })).not.toBeInTheDocument();
  });

  it("点击新增并提交调用 createModel", async () => {
    const user = userEvent.setup();
    api.createModel.mockResolvedValue({ ...mockModel, id: 2 });
    renderPage();
    await waitFor(() => expect(screen.getByText("deepseek-chat")).toBeInTheDocument());

    await user.click(screen.getByText("新增模型"));
    const nameInputs = screen.getAllByRole("textbox");
    await user.type(nameInputs[0], "gpt-4o-mini");
    await user.type(nameInputs[1], "https://api.openai.com/v1");
    await user.type(screen.getByPlaceholderText("sk-..."), "sk-test");

    // 模态框确定按钮（antd 对两字中文按钮自动加空格："确 定"）
    const okBtn = screen.getByRole("button", { name: /确\s?定$/ });
    await user.click(okBtn);

    await waitFor(() => {
      expect(api.createModel).toHaveBeenCalledTimes(1);
      expect(api.createModel.mock.calls[0][0].modelName).toBe("gpt-4o-mini");
    });
  });

  it("点击停用并在确认后调用 deactivateModel", async () => {
    const user = userEvent.setup();
    api.deactivateModel.mockResolvedValue(undefined);
    renderPage();
    await waitFor(() => expect(screen.getByText("deepseek-chat")).toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: /停\s?用/ }));
    const confirmBtns = screen.getAllByRole("button", { name: /确\s?定$/ });
    await user.click(confirmBtns[confirmBtns.length - 1]);

    await waitFor(() => {
      expect(api.deactivateModel).toHaveBeenCalledWith(1);
    });
  });

  it("点击编辑打开表单并提交调用 updateModel", async () => {
    const user = userEvent.setup();
    api.updateModel.mockResolvedValue({ ...mockModel });
    renderPage();
    await waitFor(() => expect(screen.getByText("deepseek-chat")).toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: /编\s?辑/ }));
    // 模态框打开，模型名称输入框预填了 deepseek-chat
    const nameInput = screen.getByDisplayValue("deepseek-chat");
    expect(nameInput).toBeInTheDocument();
    // 不填 apiKey 即提交（编辑时 apiKey 可选，留空表示不修改）
    await user.click(screen.getByRole("button", { name: /确\s?定$/ }));

    await waitFor(() => {
      expect(api.updateModel).toHaveBeenCalledTimes(1);
      const payload = api.updateModel.mock.calls[0][1];
      expect(payload.modelName).toBe("deepseek-chat");
      expect(payload.apiKey).toBeUndefined();
    });
  });

  // ── disableThinking（关闭推理模型思维链）────────────────────────────
  // 后端 llm_config.disable_thinking，Pydantic alias_generator 输出 camelCase。
  it("编辑时按记录回填 disableThinking 勾选状态", async () => {
    const user = userEvent.setup();
    api.updateModel.mockResolvedValue({ ...mockModel, disableThinking: true });
    api.listModels.mockResolvedValue([{ ...mockModel, disableThinking: true }]);
    renderPage();
    await waitFor(() => expect(screen.getByText("deepseek-chat")).toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: /编\s?辑/ }));

    const checkbox = await screen.findByRole("checkbox", {
      name: /关闭推理模型思维链/,
    });
    expect(checkbox).toBeChecked();
  });

  it("勾选后提交把 disableThinking: true 传给 updateModel", async () => {
    const user = userEvent.setup();
    api.updateModel.mockResolvedValue({ ...mockModel });
    api.listModels.mockResolvedValue([{ ...mockModel, disableThinking: false }]);
    renderPage();
    await waitFor(() => expect(screen.getByText("deepseek-chat")).toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: /编\s?辑/ }));
    await user.click(
      await screen.findByRole("checkbox", { name: /关闭推理模型思维链/ })
    );
    await user.click(screen.getByRole("button", { name: /确\s?定$/ }));

    await waitFor(() => {
      expect(api.updateModel).toHaveBeenCalledTimes(1);
      expect(api.updateModel.mock.calls[0][1].disableThinking).toBe(true);
    });
  });

  it("取消勾选必须传 false 而非 undefined——否则用户无法关掉已开启的开关", async () => {
    const user = userEvent.setup();
    api.updateModel.mockResolvedValue({ ...mockModel });
    api.listModels.mockResolvedValue([{ ...mockModel, disableThinking: true }]);
    renderPage();
    await waitFor(() => expect(screen.getByText("deepseek-chat")).toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: /编\s?辑/ }));
    await user.click(
      await screen.findByRole("checkbox", { name: /关闭推理模型思维链/ })
    );
    await user.click(screen.getByRole("button", { name: /确\s?定$/ }));

    await waitFor(() => {
      expect(api.updateModel).toHaveBeenCalledTimes(1);
      // 后端 LlmConfigUpdate 走 exclude_unset：传 undefined 等于"没提供" ⇒ 勾选关不掉
      expect(api.updateModel.mock.calls[0][1].disableThinking).toBe(false);
    });
  });

  it("新增时默认不勾选，勾选后随 createModel 提交", async () => {
    const user = userEvent.setup();
    api.createModel.mockResolvedValue({ ...mockModel, id: 2 });
    renderPage();
    await waitFor(() => expect(screen.getByText("deepseek-chat")).toBeInTheDocument());

    await user.click(screen.getByText("新增模型"));
    const checkbox = await screen.findByRole("checkbox", {
      name: /关闭推理模型思维链/,
    });
    expect(checkbox).not.toBeChecked();

    const nameInputs = screen.getAllByRole("textbox");
    await user.type(nameInputs[0], "minimax-m3");
    await user.type(nameInputs[1], "https://api.minimax.cn/v1");
    await user.type(screen.getByPlaceholderText("sk-..."), "sk-test");
    await user.click(checkbox);
    await user.click(screen.getByRole("button", { name: /确\s?定$/ }));

    await waitFor(() => {
      expect(api.createModel).toHaveBeenCalledTimes(1);
      expect(api.createModel.mock.calls[0][0].disableThinking).toBe(true);
    });
  });
});

// ── P1-07：能力类型（capability_type）维度 ────────────────────────────
describe("ModelConfigPage 能力类型维度", () => {
  beforeEach(() => {
    // 本块自带 fixture：清掉兄弟用例留下的调用记录，避免跨用例串味
    api.listModels.mockReset();
    api.createModel.mockReset();
    api.updateModel.mockReset();
    api.getModelDefaults.mockReset();
    api.getModelDefaults.mockResolvedValue(mockDefaults);
    api.createModel.mockResolvedValue({ ...mockModel, id: 3 });
    api.updateModel.mockResolvedValue({ ...mockModel, id: 3 });
    api.listModels.mockResolvedValue([
      { ...mockModel, id: 1, modelName: "chat-model", capabilityType: "chat" },
      { ...mockModel, id: 2, modelName: "embed-model", capabilityType: "embedding" },
    ]);
  });

  it("列表展示能力类型（chat / embedding）", async () => {
    renderPage();
    await waitFor(() => expect(screen.getByText("chat-model")).toBeInTheDocument());
    expect(screen.getByText("chat")).toBeInTheDocument();
    expect(screen.getByText("embedding")).toBeInTheDocument();
  });

  it("新建表单可选择能力类型并随提交带上 capabilityType", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText("chat-model")).toBeInTheDocument());

    await user.click(screen.getByText("新增模型"));
    // 必填项先填齐（否则表单校验拦下提交）
    const nameInputs = screen.getAllByRole("textbox");
    await user.type(nameInputs[0], "embed-model");
    await user.type(nameInputs[1], "https://api.openai.com/v1");
    await user.type(screen.getByPlaceholderText("sk-..."), "sk-test");
    // 能力类型下拉存在且可选
    const capabilitySelect = await screen.findByLabelText(/能力类型/);
    await user.click(capabilitySelect);
    // 选项文案走 i18n（"向量"），提交值才是契约值 embedding
    await user.click(await screen.findByTitle("向量"));
    const okBtn = screen.getByRole("button", { name: /确\s?定$/ });
    await user.click(okBtn);

    await waitFor(() => expect(api.createModel).toHaveBeenCalledTimes(1));
    expect(api.createModel.mock.calls[0][0].capabilityType).toBe("embedding");
  });
});

// ── 弹窗布局（Temperature 溢出 / 复选框竖排）────────────────────────────
describe("ModelConfigPage 弹窗布局", () => {
  beforeEach(() => {
    api.listModels.mockReset();
    api.listModels.mockResolvedValue([mockModel]);
    api.getModelDefaults.mockReset();
    api.getModelDefaults.mockResolvedValue(mockDefaults);
  });

  const openModal = async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText("deepseek-chat")).toBeInTheDocument());
    await user.click(screen.getByRole("button", { name: /新增模型/ }));
    const content = (await screen.findByRole("dialog")) as HTMLElement;
    return { user, content };
  };

  it("弹窗内容区可滚动（长表单不撑出窗口）", async () => {
    const { content } = await openModal();
    const scrollable = content.querySelector(".ant-modal-body") as HTMLElement;
    expect(scrollable).toBeTruthy();
    const overflowY = scrollable.style.overflowY || getComputedStyle(scrollable).overflowY;
    expect(overflowY).toBe("auto");
  });

  it("数字参数用栅格布局（Row/Col），不会横向溢出", async () => {
    const { content } = await openModal();
    const rows = content.querySelectorAll(".ant-row");
    expect(rows.length).toBeGreaterThanOrEqual(2);
    // 栅格内每个输入占一列（Col），不是固定 140px 的 Space flex
    const cols = content.querySelectorAll(".ant-row .ant-col");
    expect(cols.length).toBeGreaterThanOrEqual(6);
  });

  it("「关闭推理模型思维链」是复选框自身文案（横向排列，不被挤成竖排）", async () => {
    const { content } = await openModal();
    const checkbox = content.querySelector(
      ".ant-checkbox-wrapper",
    ) as HTMLElement;
    expect(checkbox).toBeTruthy();
    // 文案在 checkbox 自身内部（不是 Form.Item 的 label）⇒ 宽度不足也不会逐字竖排
    expect(checkbox.textContent ?? "").toContain("关闭推理模型思维链");
    // 输入框仍在同一弹窗内
    const temperature = content.querySelector(
      "#temperature",
    ) as HTMLElement;
    expect(temperature).toBeTruthy();
  });
});

// ── V1.4 D04.03：新建页读取后端唯一默认值（不硬编码 1/1） ────────────────
describe("ModelConfigPage 新建默认值（V1.4 D04.03）", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    api.listModels.mockResolvedValue([mockModel]);
    api.getModelDefaults.mockResolvedValue(mockDefaults);
    api.createModel.mockResolvedValue({ ...mockModel, id: 2 });
  });

  it("空白新建从后端读取 weight=10 / costThreshold=0.05 并随创建提交", async () => {
    const user = userEvent.setup();
    renderPage();
    await waitFor(() => expect(screen.getByText("deepseek-chat")).toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: /新增模型/ }));
    await screen.findByRole("dialog");

    expect(api.getModelDefaults).toHaveBeenCalledTimes(1);
    await waitFor(() => {
      expect((document.getElementById("weight") as HTMLInputElement).value).toBe("10");
      expect(
        (document.getElementById("costThreshold") as HTMLInputElement).value,
      ).toBe("0.05");
      expect(
        (document.getElementById("maxInputTokens") as HTMLInputElement).value,
      ).toBe("8000");
    });

    const nameInputs = screen.getAllByRole("textbox");
    await user.type(nameInputs[0], "backend-default-model");
    await user.type(nameInputs[1], "https://api.openai.com/v1");
    await user.type(screen.getByPlaceholderText("sk-..."), "sk-test");
    await user.click(screen.getByRole("button", { name: /确\s?定$/ }));

    await waitFor(() => expect(api.createModel).toHaveBeenCalledTimes(1));
    const payload = api.createModel.mock.calls[0][0];
    expect(payload.weight).toBe(10);
    expect(Number(payload.costThreshold)).toBe(0.05);
    expect(payload.maxInputTokens).toBe(8000);
  });

  it("编辑历史配置不读取默认值，保留管理员已配置的 weight/costThreshold", async () => {
    const user = userEvent.setup();
    api.updateModel.mockResolvedValue({ ...mockModel });
    renderPage();
    await waitFor(() => expect(screen.getByText("deepseek-chat")).toBeInTheDocument());

    await user.click(screen.getByRole("button", { name: /编\s?辑/ }));
    await screen.findByRole("dialog");
    expect(api.getModelDefaults).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: /确\s?定$/ }));
    await waitFor(() => expect(api.updateModel).toHaveBeenCalledTimes(1));
    const payload = api.updateModel.mock.calls[0][1];
    // mockModel: weight=2, costThreshold=1（管理员显式值，不得被默认值覆盖）
    expect(payload.weight).toBe(2);
    expect(Number(payload.costThreshold)).toBe(1);
  });
});
