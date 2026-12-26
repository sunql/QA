/** ONT-09 模板导入与确认弹窗（本体页「导入模板」入口）。
 *
 * 能力：
 * - 下载内置模板（JSON / Excel）与导出当前生效版本体；
 * - 上传版本化 JSON / Excel → 只读预检（零写入）：差异统计、逐行错误定位、
 *   冲突与修复提示、缺行不删策略；
 * - 确认生成草稿（仅 admin；草稿层开关关闭时明确提示）：把预览响应里的
 *   ``inputDigest`` / ``previewDigest`` / ``baseReleaseId`` 原样带回后端重验；
 *   重复提交幂等返回同一批次号。
 */

import { useCallback, useEffect, useState } from "react";
import {
  Alert,
  Button,
  Descriptions,
  Modal,
  Space,
  Typography,
  Upload,
  message,
} from "antd";
import { UploadOutlined } from "@ant-design/icons";
import type { UploadFile } from "antd/es/upload/interface";
import { useTranslation } from "../../i18n";
import { useAuthStore } from "../../stores/authStore";
import { downloadBlob } from "../../utils/download";
import type {
  OntologyTemplateSummary,
  TemplateApplyResult,
  TemplatePreviewResult,
} from "../../types/ontologyImport";
import {
  applyImportJson,
  applyImportXlsx,
  downloadImportTemplate,
  exportCurrentOntology,
  importErrorMessage,
  listImportTemplates,
  previewImportJson,
  previewImportXlsx,
} from "./ontologyImportApi";
import {
  ApplyResultPanel,
  ChangesTable,
  IssuesTable,
  SummaryTable,
  TemplatesSection,
  hasConflicts,
} from "./OntologyImportPanels";

const { Text } = Typography;

interface OntologyImportModalProps {
  open: boolean;
  onClose: () => void;
  onDraftCreated?: (result: TemplateApplyResult) => void;
}

type LoadedInput =
  | { kind: "json"; template: Record<string, unknown> }
  | { kind: "xlsx"; file: File }
  | null;

export default function OntologyImportModal({
  open,
  onClose,
  onDraftCreated,
}: OntologyImportModalProps): JSX.Element {
  const { t } = useTranslation();
  const user = useAuthStore((s) => s.user);
  const isAdmin = (user?.roles ?? []).includes("admin");

  const [templates, setTemplates] = useState<OntologyTemplateSummary[]>([]);
  const [loadingTemplates, setLoadingTemplates] = useState(false);
  const [loaded, setLoaded] = useState<LoadedInput>(null);
  const [fileName, setFileName] = useState<string>("");
  const [preview, setPreview] = useState<TemplatePreviewResult | null>(null);
  const [previewing, setPreviewing] = useState(false);
  const [previewError, setPreviewError] = useState<string>("");
  const [applying, setApplying] = useState(false);
  const [applyError, setApplyError] = useState<string>("");
  const [applyResult, setApplyResult] = useState<TemplateApplyResult | null>(null);

  const resetState = useCallback(() => {
    setLoaded(null);
    setFileName("");
    setPreview(null);
    setPreviewError("");
    setApplyError("");
    setApplyResult(null);
  }, []);

  useEffect(() => {
    if (!open) {
      resetState();
      return;
    }
    let cancelled = false;
    setLoadingTemplates(true);
    listImportTemplates()
      .then((rows) => {
        if (!cancelled) setTemplates(rows);
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setPreviewError(
            importErrorMessage(error, t("forms.ontology.import.loadTemplatesFailed")),
          );
        }
      })
      .finally(() => {
        if (!cancelled) setLoadingTemplates(false);
      });
    return () => {
      cancelled = true;
    };
  }, [open, resetState, t]);

  const runPreview = useCallback(
    async (input: LoadedInput) => {
      if (!input) return;
      setPreviewing(true);
      setPreviewError("");
      setApplyError("");
      setApplyResult(null);
      setPreview(null);
      try {
        const result =
          input.kind === "json"
            ? await previewImportJson(input.template)
            : await previewImportXlsx(input.file);
        setPreview(result);
      } catch (error: unknown) {
        setPreviewError(
          t("forms.ontology.import.previewFailed", {
            message: importErrorMessage(
              error,
              t("forms.ontology.import.previewFailedFallback"),
            ),
          }),
        );
      } finally {
        setPreviewing(false);
      }
    },
    [t],
  );

  const handleFile = useCallback(
    async (file: UploadFile) => {
      const raw = file as unknown as File;
      const name = raw.name || "";
      setFileName(name);
      setApplyResult(null);
      const lower = name.toLowerCase();
      if (lower.endsWith(".xlsx")) {
        const input: LoadedInput = { kind: "xlsx", file: raw };
        setLoaded(input);
        await runPreview(input);
        return;
      }
      if (!lower.endsWith(".json")) {
        setLoaded(null);
        setPreview(null);
        setPreviewError(t("forms.ontology.import.unsupportedFile"));
        return;
      }
      try {
        const text = await raw.text();
        if (!text.trim()) {
          setLoaded(null);
          setPreview(null);
          setPreviewError(t("forms.ontology.import.fileEmpty"));
          return;
        }
        const parsed = JSON.parse(text) as Record<string, unknown>;
        const input: LoadedInput = { kind: "json", template: parsed };
        setLoaded(input);
        await runPreview(input);
      } catch (error: unknown) {
        setLoaded(null);
        setPreview(null);
        setPreviewError(
          t("forms.ontology.import.invalidJson", {
            message: importErrorMessage(
              error,
              t("forms.ontology.import.invalidJsonFallback"),
            ),
          }),
        );
      }
      return false;
    },
    [runPreview, t],
  );

  const handleDownload = useCallback(
    async (code: string, format: "json" | "xlsx") => {
      try {
        const blob = await downloadImportTemplate(code, format);
        downloadBlob(blob, `ontology_template_${code}.${format}`);
      } catch (error: unknown) {
        message.error(importErrorMessage(error, t("forms.ontology.import.downloadFailed")));
      }
    },
    [t],
  );

  const handleExport = useCallback(
    async (format: "json" | "xlsx") => {
      try {
        const blob = await exportCurrentOntology(format);
        downloadBlob(blob, `ontology_export.${format}`);
      } catch (error: unknown) {
        message.error(importErrorMessage(error, t("forms.ontology.import.downloadFailed")));
      }
    },
    [t],
  );

  const conflicts = preview ? hasConflicts(preview.summary) : false;
  const canApply =
    isAdmin &&
    !!preview &&
    !preview.hasErrors &&
    !conflicts &&
    preview.apply.available &&
    !!preview.inputDigest &&
    !!preview.previewDigest &&
    !!loaded;

  const handleConfirm = useCallback(async () => {
    if (!preview || !loaded || !preview.inputDigest || !preview.previewDigest) return;
    setApplying(true);
    setApplyError("");
    setApplyResult(null);
    try {
      const expect = {
        inputDigest: preview.inputDigest,
        previewDigest: preview.previewDigest,
        baseReleaseId: preview.baseReleaseId,
      };
      const result =
        loaded.kind === "json"
          ? await applyImportJson({ template: loaded.template, ...expect })
          : await applyImportXlsx(loaded.file, expect);
      setApplyResult(result);
      onDraftCreated?.(result);
    } catch (error: unknown) {
      setApplyError(
        t("forms.ontology.import.applyFailed", {
          message: importErrorMessage(
            error,
            t("forms.ontology.import.applyFailedFallback"),
          ),
        }),
      );
    } finally {
      setApplying(false);
    }
  }, [loaded, onDraftCreated, preview, t]);

  const deletion = preview?.deletion;
  const notInTemplate = deletion
    ? Object.values(deletion.existingNotInTemplate).reduce((sum, n) => sum + n, 0)
    : 0;

  return (
    <Modal
      title={t("forms.ontology.import.title")}
      open={open}
      onCancel={onClose}
      width={980}
      style={{ maxWidth: "96vw", top: 16 }}
      destroyOnHidden
      footer={
        <Space>
          <Button onClick={onClose}>{t("forms.ontology.import.closeButton")}</Button>
          <Button
            type="primary"
            loading={applying}
            disabled={!canApply}
            onClick={() => void handleConfirm()}
          >
            {t("forms.ontology.import.confirm")}
          </Button>
        </Space>
      }
    >
      <div style={{ maxHeight: "72vh", overflowY: "auto", paddingRight: 4 }}>
        <TemplatesSection
          templates={templates}
          loading={loadingTemplates}
          onDownload={(code, format) => void handleDownload(code, format)}
          onExport={(format) => void handleExport(format)}
        />
        <section style={{ marginTop: 16 }} aria-label={t("forms.ontology.import.uploadTitle")}>
          <Space wrap>
            <Text strong>{t("forms.ontology.import.uploadTitle")}</Text>
            <Upload
              accept=".json,.xlsx"
              showUploadList={false}
              maxCount={1}
              beforeUpload={(file) => {
                void handleFile(file as unknown as UploadFile);
                return false;
              }}
            >
              <Button icon={<UploadOutlined />} loading={previewing}>
                {t("forms.ontology.import.uploadChoose")}
              </Button>
            </Upload>
            <Text type="secondary">{t("forms.ontology.import.uploadHint")}</Text>
            {fileName && (
              <Text type="secondary">
                {t("forms.ontology.import.uploadedFile", { name: fileName })}
              </Text>
            )}
          </Space>
        </section>
        {previewError && (
          <Alert type="error" showIcon style={{ marginTop: 12 }} message={previewError} />
        )}
        {!preview && !previewing && !previewError && (
          <Alert
            type="info"
            showIcon
            style={{ marginTop: 12 }}
            message={t("forms.ontology.import.noPreview")}
          />
        )}
        {preview && (
          <section style={{ marginTop: 16 }} aria-label={t("forms.ontology.import.previewTitle")}>
            <Text strong>{t("forms.ontology.import.previewTitle")}</Text>
            <Descriptions size="small" column={2} style={{ marginTop: 8 }}>
              <Descriptions.Item label={t("forms.ontology.import.protocolVersion")}>
                {preview.protocolVersion}
              </Descriptions.Item>
              <Descriptions.Item label={t("forms.ontology.import.baseline")}>
                {preview.baseReleaseId ?? t("forms.ontology.import.baselineNone")}
              </Descriptions.Item>
              <Descriptions.Item label={t("forms.ontology.import.inputDigest")}>
                <Text code>{preview.inputDigest ? preview.inputDigest.slice(0, 16) : "-"}</Text>
              </Descriptions.Item>
              <Descriptions.Item label={t("forms.ontology.import.previewDigest")}>
                <Text code>{preview.previewDigest ? preview.previewDigest.slice(0, 16) : "-"}</Text>
              </Descriptions.Item>
              <Descriptions.Item label={t("forms.ontology.import.colCounts")}>
                {t("forms.ontology.import.issueCount", {
                  errors: preview.errorCount,
                  warnings: preview.warningCount,
                })}
              </Descriptions.Item>
              <Descriptions.Item label={t("forms.ontology.import.writesPerformed")}>
                {preview.writesPerformed}
              </Descriptions.Item>
            </Descriptions>
            {preview.hasErrors && (
              <Alert
                type="error"
                showIcon
                style={{ marginTop: 8 }}
                message={t("forms.ontology.import.hasErrors")}
              />
            )}
            {!preview.hasErrors && conflicts && (
              <Alert
                type="warning"
                showIcon
                style={{ marginTop: 8 }}
                message={t("forms.ontology.import.hasConflicts")}
              />
            )}
            {!preview.apply.available && (
              <Alert
                type="warning"
                showIcon
                style={{ marginTop: 8 }}
                message={t("forms.ontology.import.applyUnavailable", {
                  message: preview.apply.message,
                })}
              />
            )}
            {!isAdmin && (
              <Alert
                type="info"
                showIcon
                style={{ marginTop: 8 }}
                message={t("forms.ontology.import.applyNonAdmin")}
              />
            )}
            {preview.issues.length > 0 && (
              <>
                <Text strong style={{ display: "block", marginTop: 12 }}>
                  {t("forms.ontology.import.issuesTitle")}
                </Text>
                <IssuesTable issues={preview.issues} />
              </>
            )}
            {!preview.diffSkipped && (
              <>
                <Text strong style={{ display: "block", marginTop: 12 }}>
                  {t("forms.ontology.import.summaryTitle")}
                </Text>
                <SummaryTable summary={preview.summary} />
                <Text type="secondary" style={{ display: "block", marginTop: 8 }}>
                  {t("forms.ontology.import.deletionPolicy", {
                    count: notInTemplate,
                    wouldDelete: deletion?.wouldDelete ?? 0,
                  })}
                </Text>
                {preview.changes.length > 0 && (
                  <>
                    <Text strong style={{ display: "block", marginTop: 12 }}>
                      {t("forms.ontology.import.changesTitle")}
                    </Text>
                    <ChangesTable changes={preview.changes} />
                  </>
                )}
              </>
            )}
          </section>
        )}
        {applyError && (
          <Alert type="error" showIcon style={{ marginTop: 12 }} message={applyError} />
        )}
        {applyResult && <ApplyResultPanel result={applyResult} />}
      </div>
    </Modal>
  );
}
