import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type {
  TemplateApplyResult,
  TemplatePreviewResult,
} from "../types/ontologyImport";
import { useAuthStore } from "../stores/authStore";
import type { AuthMeRead } from "../types/auth";

const api = vi.hoisted(() => ({
  listImportTemplates: vi.fn(),
  downloadImportTemplate: vi.fn(),
  exportCurrentOntology: vi.fn(),
  previewImportJson: vi.fn(),
  previewImportXlsx: vi.fn(),
  applyImportJson: vi.fn(),
  applyImportXlsx: vi.fn(),
  importErrorMessage: vi.fn((error: unknown, fallback: string) =>
    error instanceof Error && error.message ? error.message : fallback,
  ),
}));
vi.mock("../components/ontology/ontologyImportApi", () => api);

const downloadBlobMock = vi.hoisted(() => vi.fn());
vi.mock("../utils/download", () => ({ downloadBlob: downloadBlobMock }));

import OntologyImportModal from "../components/ontology/OntologyImportModal";

const ADMIN: AuthMeRead = {
  id: 1,
  username: "admin",
  displayName: "管理员",
  email: null,
  enabled: true,
  mustChangePassword: false,
  roles: ["admin"],
  organizations: [],
  tenantId: "default",
  lastLoginAt: null,
};
const PLAIN: AuthMeRead = { ...ADMIN, id: 2, username: "user", roles: ["user"] };

function previewBody(overrides: Partial<TemplatePreviewResult> = {}): TemplatePreviewResult {
  return {
    protocolVersion: "v152-int02/1.0",
    schemaVersion: "ont-template/v1",
    templateCode: "procure",
    templateVersion: "1.0.0",
    dryRun: true,
    writesPerformed: 0,
    hasErrors: false,
    diffSkipped: false,
    issues: [],
    errorCount: 0,
    warningCount: 0,
    summary: {
      classes: { added: 1, modified: 0, conflict: 0, unchanged: 0, total: 1 },
      properties: { added: 0, modified: 0, conflict: 0, unchanged: 0, total: 0 },
      joins: { added: 0, modified: 0, conflict: 0, unchanged: 0, total: 0 },
      relations: { added: 0, modified: 0, conflict: 0, unchanged: 0, total: 0 },
    },
    changes: [
      {
        entityType: "class",
        code: "NEW_CLASS",
        status: "added",
        sheet: null,
        row: null,
        fields: [],
        reason: null,
        fixHint: null,
        dependsOn: [],
      },
    ],
    resolvedOrder: ["NEW_CLASS"],
    deletion: { policy: "none", wouldDelete: 0, existingNotInTemplate: { classes: 2 } },
    apply: {
      available: true,
      target: "draft",
      blocker: null,
      message: "可提交",
    },
    baseReleaseId: 7,
    inputDigest: "a".repeat(64),
    previewDigest: "b".repeat(64),
    ...overrides,
  };
}

function applyBody(overrides: Partial<TemplateApplyResult> = {}): TemplateApplyResult {
  return {
    protocolVersion: "v152-int02/1.0",
    draftKey: "ont09-abc",
    status: "DRAFT",
    created: true,
    idempotent: false,
    baseReleaseId: 7,
    inputDigest: "a".repeat(64),
    previewDigest: "b".repeat(64),
    itemCount: 1,
    itemsByKind: { CLASS: 1 },
    summary: previewBody().summary,
    releaseId: null,
    message: "草稿已创建",
    ...overrides,
  };
}

function renderModal(onClose = vi.fn(), onDraftCreated = vi.fn()) {
  return render(
    <OntologyImportModal open onClose={onClose} onDraftCreated={onDraftCreated} />,
  );
}

function jsonFile(content: string, name = "template.json"): File {
  const file = new File([content], name, { type: "application/json" });
  Object.defineProperty(file, "text", {
    configurable: true,
    value: () => Promise.resolve(content),
  });
  return file;
}

function uploadFile(file: File): void {
  const input = document.querySelector('input[type="file"]') as HTMLInputElement;
  Object.defineProperty(input, "files", { configurable: true, value: [file] });
  fireEvent.change(input);
}

describe("OntologyImportModal", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAuthStore.setState({ user: ADMIN });
    api.listImportTemplates.mockResolvedValue([
      {
        templateCode: "procurement",
        templateName: "采购行业模板",
        templateVersion: "1.0.0",
        schemaVersion: "ont-template/v1",
        description: null,
        classCount: 6,
        propertyCount: 20,
        joinCount: 3,
        relationCount: 2,
      },
    ]);
    api.downloadImportTemplate.mockResolvedValue(new Blob(["{}"]));
    api.exportCurrentOntology.mockResolvedValue(new Blob(["{}"]));
    api.previewImportJson.mockResolvedValue(previewBody());
    api.previewImportXlsx.mockResolvedValue(previewBody());
    api.applyImportJson.mockResolvedValue(applyBody());
    api.applyImportXlsx.mockResolvedValue(applyBody());
  });

  it("打开即加载模板目录，可下载模板与导出当前本体", async () => {
    const user = userEvent.setup();
    renderModal();
    expect(api.listImportTemplates).toHaveBeenCalled();
    await waitFor(() => expect(screen.getByText("采购行业模板")).toBeInTheDocument());
    expect(screen.getByText("procurement @ 1.0.0")).toBeInTheDocument();
    const jsonButton = screen
      .getAllByRole("button")
      .find((button) => button.textContent === "JSON");
    expect(jsonButton).toBeDefined();
    await user.click(jsonButton as HTMLButtonElement);
    await waitFor(() =>
      expect(api.downloadImportTemplate).toHaveBeenCalledWith("procurement", "json"),
    );
    expect(downloadBlobMock).toHaveBeenCalledWith(
      expect.any(Blob),
      "ontology_template_procurement.json",
    );
    await user.click(screen.getByRole("button", { name: /导出当前本体 Excel/ }));
    await waitFor(() =>
      expect(api.exportCurrentOntology).toHaveBeenCalledWith("xlsx"),
    );
  });

  it("上传 JSON 模板 → 预览展示差异/摘要/协议版本 → 确认创建草稿", async () => {
    const user = userEvent.setup();
    const onDraftCreated = vi.fn();
    renderModal(vi.fn(), onDraftCreated);
    await waitFor(() => expect(api.listImportTemplates).toHaveBeenCalled());

    const template = { schemaVersion: "ont-template/v1", classes: [{ code: "NEW_CLASS" }] };
    uploadFile(jsonFile(JSON.stringify(template)));
    await waitFor(() =>
      expect(api.previewImportJson).toHaveBeenCalledWith(template),
    );
    await waitFor(() =>
      expect(screen.getByText("预检结果（只读，零写入）")).toBeInTheDocument(),
    );
    expect(screen.getByText("v152-int02/1.0")).toBeInTheDocument();
    expect(screen.getByText("7")).toBeInTheDocument();
    expect(screen.getByText("NEW_CLASS")).toBeInTheDocument();
    expect(screen.getByText("已写入次数")).toBeInTheDocument();
    // 仅预检不生成可点链接
    expect(screen.queryByTestId("ontology-import-open-draft-management")).toBeNull();

    const confirm = screen.getByRole("button", { name: "确认生成草稿" });
    expect(confirm).toBeEnabled();
    await user.click(confirm);
    await waitFor(() =>
      expect(api.applyImportJson).toHaveBeenCalledWith({
        template,
        inputDigest: "a".repeat(64),
        previewDigest: "b".repeat(64),
        baseReleaseId: 7,
      }),
    );
    await waitFor(() =>
      expect(screen.getByText("草稿已生成（审批发布前生效版不变）")).toBeInTheDocument(),
    );
    expect(screen.getByText("ont09-abc")).toBeInTheDocument();
    expect(onDraftCreated).toHaveBeenCalledWith(applyBody());
    const link = screen.getByTestId("ontology-import-open-draft-management");
    expect(link.getAttribute("href")).toBe("/ontology?tab=drafts&draftKey=ont09-abc");
  });

  it("上传 xlsx → 走 xlsx 预览与确认（带摘要与基线）", async () => {
    const user = userEvent.setup();
    renderModal();
    await waitFor(() => expect(api.listImportTemplates).toHaveBeenCalled());
    const file = new File(["xlsx-bytes"], "template.xlsx");
    uploadFile(file);
    await waitFor(() => expect(api.previewImportXlsx).toHaveBeenCalledWith(file));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "确认生成草稿" })).toBeEnabled(),
    );
    await user.click(screen.getByRole("button", { name: "确认生成草稿" }));
    await waitFor(() =>
      expect(api.applyImportXlsx).toHaveBeenCalledWith(file, {
        inputDigest: "a".repeat(64),
        previewDigest: "b".repeat(64),
        baseReleaseId: 7,
      }),
    );
  });

  it("错误模板：展示逐行定位与修复提示，确认按钮禁用", async () => {
    api.previewImportJson.mockResolvedValue(
      previewBody({
        hasErrors: true,
        diffSkipped: true,
        errorCount: 1,
        issues: [
          {
            severity: "error",
            code: "MISSING_REQUIRED_COLUMN",
            message: "缺少必填列 dataType",
            fixHint: "补回该列",
            file: "t.xlsx",
            sheet: "Properties",
            row: 1,
            column: "dataType",
            field: "dataType",
            path: null,
            value: null,
          },
        ],
        changes: [],
        summary: {},
      }),
    );
    renderModal();
    await waitFor(() => expect(api.listImportTemplates).toHaveBeenCalled());
    uploadFile(jsonFile('{"schemaVersion":"ont-template/v1"}'));
    await waitFor(() => expect(screen.getByText("MISSING_REQUIRED_COLUMN")).toBeInTheDocument());
    expect(screen.getByText("缺少必填列 dataType")).toBeInTheDocument();
    expect(screen.getByText("补回该列")).toBeInTheDocument();
    expect(screen.getByText(/Properties \/ row 1 \/ dataType/)).toBeInTheDocument();
    expect(screen.getByText("模板存在错误，请先修复后再确认")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "确认生成草稿" })).toBeDisabled();
  });

  it("冲突或草稿层关闭或非管理员：明确提示且不可确认", async () => {
    useAuthStore.setState({ user: PLAIN });
    api.previewImportJson.mockResolvedValue(
      previewBody({
        summary: {
          classes: { added: 0, modified: 0, conflict: 1, unchanged: 0, total: 1 },
        },
        apply: {
          available: false,
          target: "draft",
          blocker: "ENABLE_KNOWLEDGE_DRAFT",
          message: "草稿层未启用",
        },
      }),
    );
    renderModal();
    await waitFor(() => expect(api.listImportTemplates).toHaveBeenCalled());
    uploadFile(jsonFile('{"schemaVersion":"ont-template/v1"}'));
    await waitFor(() =>
      expect(screen.getByText("模板存在冲突项，请先解决冲突后再确认")).toBeInTheDocument(),
    );
    expect(screen.getByText("暂不能确认：草稿层未启用")).toBeInTheDocument();
    expect(screen.getByText(/仅管理员可确认生成草稿/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "确认生成草稿" })).toBeDisabled();
  });

  it("非法 JSON / 预览失败 / 确认失败均展示可操作错误", async () => {
    renderModal();
    await waitFor(() => expect(api.listImportTemplates).toHaveBeenCalled());
    uploadFile(jsonFile("not json"));
    await waitFor(() => expect(screen.getByText(/JSON 解析失败/)).toBeInTheDocument());

    api.previewImportJson.mockRejectedValueOnce(new Error("后端不可用"));
    uploadFile(jsonFile('{"schemaVersion":"ont-template/v1"}'));
    await waitFor(() => expect(screen.getByText(/后端不可用/)).toBeInTheDocument());

    api.previewImportJson.mockResolvedValue(previewBody());
    api.applyImportJson.mockRejectedValueOnce(
      Object.assign(new Error("预览后发生并发修改，请重新预览"), { code: "ONT09_PREVIEW_STALE" }),
    );
    const user = userEvent.setup();
    uploadFile(jsonFile('{"schemaVersion":"ont-template/v1"}'));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "确认生成草稿" })).toBeEnabled(),
    );
    await user.click(screen.getByRole("button", { name: "确认生成草稿" }));
    await waitFor(() =>
      expect(screen.getByText(/预览后发生并发修改，请重新预览/)).toBeInTheDocument(),
    );
  });

  it("模板加载失败 / 下载失败 / 导出失败 / 不支持文件 / 空文件均给出提示", async () => {
    api.listImportTemplates.mockRejectedValueOnce(new Error("网络异常"));
    const first = renderModal();
    await waitFor(() => expect(screen.getByText("网络异常")).toBeInTheDocument());
    first.unmount();

    api.listImportTemplates.mockResolvedValue([
      {
        templateCode: "procurement",
        templateName: "采购行业模板",
        templateVersion: "1.0.0",
        schemaVersion: "ont-template/v1",
        description: null,
        classCount: 1,
        propertyCount: 1,
        joinCount: 0,
        relationCount: 0,
      },
    ]);
    api.downloadImportTemplate.mockRejectedValueOnce(new Error("下载被拒"));
    api.exportCurrentOntology.mockRejectedValueOnce(new Error("导出失败"));
    const user = userEvent.setup();
    renderModal();
    await waitFor(() => expect(screen.getByText("采购行业模板")).toBeInTheDocument());
    const jsonButton = screen
      .getAllByRole("button")
      .find((button) => button.textContent === "JSON");
    await user.click(jsonButton as HTMLButtonElement);
    await waitFor(() => expect(api.downloadImportTemplate).toHaveBeenCalled());
    await user.click(screen.getByRole("button", { name: /导出当前本体 Excel/ }));
    await waitFor(() => expect(api.exportCurrentOntology).toHaveBeenCalled());

    uploadFile(new File(["txt"], "notes.txt"));
    await waitFor(() =>
      expect(screen.getByText("仅支持 .json 或 .xlsx 模板文件")).toBeInTheDocument(),
    );
    uploadFile(jsonFile("   "));
    await waitFor(() => expect(screen.getByText("文件为空")).toBeInTheDocument());
  });

  it("已发布 / 幂等 / 无差异回执展示对应标题", async () => {
    const user = userEvent.setup();
    api.listImportTemplates.mockResolvedValue([]);
    api.previewImportJson.mockResolvedValue(previewBody());
    api.applyImportJson
      .mockResolvedValueOnce(
        applyBody({
          draftKey: null,
          status: "NO_CHANGES",
          created: false,
          idempotent: false,
          itemCount: 0,
          itemsByKind: {},
          message: "模板与现行生效版无差异，未创建草稿",
        }),
      )
      .mockResolvedValueOnce(
        applyBody({
          status: "PUBLISHED",
          created: false,
          idempotent: true,
          releaseId: 99,
          message: "同一批次已存在：未重复创建（幂等）",
        }),
      );
    renderModal();
    await waitFor(() => expect(api.listImportTemplates).toHaveBeenCalled());
    uploadFile(jsonFile('{"schemaVersion":"ont-template/v1"}'));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "确认生成草稿" })).toBeEnabled(),
    );
    await user.click(screen.getByRole("button", { name: "确认生成草稿" }));
    await waitFor(() =>
      expect(screen.getByText("无差异（未创建草稿）")).toBeInTheDocument(),
    );
    await user.click(screen.getByRole("button", { name: "确认生成草稿" }));
    await waitFor(() =>
      expect(screen.getByText("同一批次已存在（幂等，未重复创建）")).toBeInTheDocument(),
    );
    expect(screen.getByText("99", { exact: false })).toBeInTheDocument();
  });

  it("关闭按钮触发 onClose", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();
    renderModal(onClose);
    await waitFor(() => expect(api.listImportTemplates).toHaveBeenCalled());
    await user.click(screen.getByRole("button", { name: /关\s*闭/ }));
    expect(onClose).toHaveBeenCalled();
  });
});
