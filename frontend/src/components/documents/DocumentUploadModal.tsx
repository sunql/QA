/** 文档上传（**批量**）：多选文件 + 共用元数据 + 串行上传 + 逐文件结果。
 *
 * 为什么串行：每个文件都要落 MinIO、登记处理任务；并发会把后端打满。
 * 失败不中断：逐条记录，可在弹窗里**只重试失败项**。
 *
 * 与后端契约：`POST /documents/upload-async`（单文件，202/201 回执）——
 * 解析/索引由后台 Worker 异步做，**弹窗可随时关闭，后台继续**。
 * 新端点未部署（404）时自动回落旧的同步接口 `POST /documents/upload`。
 */

import { useState } from "react";
import {
  Alert,
  Form,
  Input,
  List,
  Modal,
  Progress,
  Radio,
  Select,
  Space,
  Tag,
  Upload,
  message,
} from "antd";
import { UploadOutlined } from "@ant-design/icons";
import { DatePicker } from "antd";
import type { UploadFile } from "antd/es/upload/interface";
import {
  createDocumentVersion,
  isContentDuplicateError,
  pickErrorMessage,
  uploadDocumentAsync,
  type DocumentProcessingMode,
} from "../../api/document";
import {
  DOCUMENT_SECURITY_OPTIONS,
  DOCUMENT_TYPE_FALLBACK_OPTIONS,
} from "../../types/document";
import { useDictionaryItems } from "../../hooks/useDictionaryItems";
import { DOCUMENT_UPLOAD_ACCEPT, DOCUMENT_UPLOAD_HINT } from "../../utils/uploadAccept";
import { toIsoDateParam } from "../../utils/dateParam";

/** 处理模式选项：建索引 / 仅归档。 */
const PROCESSING_MODE_OPTIONS: { value: DocumentProcessingMode; label: string }[] = [
  { value: "INDEX", label: "建知识索引" },
  { value: "ARCHIVE_ONLY", label: "仅归档" },
];

/** 版本标签最大长度（与后端契约一致）。 */
const VERSION_LABEL_MAX_LEN = 20;

interface FileOutcome {
  uid: string;
  name: string;
  /**
   * ``skip`` = 内容已入库（后端 409 去重保护），**不是失败**：
   * 该文件本来就躺在文档库里，重试永远不会成功 ⇒ 不能算失败、不能进「重试失败项」。
   */
  status: "ok" | "fail" | "skip";
  detail: string;
  /** 是否走了异步归档（false = 回落旧同步接口）。 */
  archived: boolean;
  /** 是否**已排队后台建索引**（仅 INDEX 异步成功为 true；ARCHIVE_ONLY 为 false）。 */
  processing: boolean;
  /** 库中已存在的**同名**文档 id（后端非阻断提示）；无同名时为 null。 */
  nameConflictId?: string | null;
}

/**
 * 批量上传成功后的聚合 toast 文案。
 *
 * 「已归档」与「后台处理中」是两件事：ARCHIVE_ONLY 只归档、**不排队建索引**，
 * 声称「后台处理中」会让用户等一个永远不来的索引结果。故按处理模式分开计数。
 */
export function buildUploadSuccessToast(
  outcomes: readonly { archived: boolean; processing: boolean }[],
  skipped = 0,
  nameConflicts = 0,
): string {
  const total = outcomes.length;
  const processingCount = outcomes.filter((item) => item.processing).length;
  const archivedOnlyCount = outcomes.filter(
    (item) => item.archived && !item.processing,
  ).length;
  const conflictSuffix =
    nameConflicts > 0
      ? `；⚠ ${nameConflicts} 个与已有文档同名（如需更新请用「换版」）`
      : "";
  // 全部被去重跳过 ⇒ 没有任何文件入库，不能复用「已归档」的话术
  if (total === 0 && skipped > 0) {
    return `内容重复，已跳过 ${skipped} 个文件（未重复入库）`;
  }
  const suffix =
    (skipped > 0 ? `；跳过 ${skipped} 个重复文件` : "") + conflictSuffix;
  if (processingCount > 0 && archivedOnlyCount > 0) {
    return `已归档（后台处理中 ${processingCount} 个，仅归档 ${archivedOnlyCount} 个）${suffix}`;
  }
  if (processingCount > 0) {
    return `已归档，后台处理中（${total} 个文件）${suffix}`;
  }
  if (archivedOnlyCount > 0) {
    return `已归档（未建索引）（${total} 个文件）${suffix}`;
  }
  return `批量上传完成：${total} 个文件${suffix}`;
}

/** 换版模式上下文：单文件上传新字节，版本标签 / 生效日期可选。 */
export interface VersionModeContext {
  catalogId: number;
  documentName: string;
  /** 当前投影版本标签（无版本行时为 null）。 */
  currentVersion: string | null;
}

interface Props {
  open: boolean;
  onClose: () => void;
  /** 全部成功：关闭并刷新 */
  onUploaded: () => void;
  /** 部分成功（弹窗保持打开展示结果）：父页面也要刷新列表，别等用户手动点刷新 */
  onPartiallyUploaded?: () => void;
  /** 有值 ⇒ 换版模式：单文件 + createDocumentVersion，隐藏处理方式选择（换版仅 INDEX）。 */
  versionMode?: VersionModeContext;
}

export default function DocumentUploadModal({
  open,
  onClose,
  onUploaded,
  onPartiallyUploaded,
  versionMode,
}: Props) {
  const [form] = Form.useForm();
  // 文档类型走字典（运行时 12 种 SSOT）；fallback 传模块级常量（引用稳定）
  const { items: documentTypeOptions } = useDictionaryItems(
    "DOCUMENT_TYPE",
    DOCUMENT_TYPE_FALLBACK_OPTIONS,
  );
  const [files, setFiles] = useState<UploadFile[]>([]);
  const [outcomes, setOutcomes] = useState<FileOutcome[]>([]);
  const [uploading, setUploading] = useState(false);
  const [done, setDone] = useState(0);

  const reset = () => {
    setFiles([]);
    setOutcomes([]);
    setDone(0);
    form.resetFields();
  };

  const close = () => {
    // 新语义：弹窗**随时可关** —— 原件归档与解析索引在服务端后台继续，
    // 不再是「关闭即中止」。上传中关闭时不重置状态（队列仍在跑，结束后自己收尾）。
    if (!uploading) reset();
    onClose();
  };

  const runQueue = async (queue: UploadFile[]) => {
    const values = await form.validateFields();
    const opts = {
      documentType: values.documentType,
      version: values.version,
      owner: values.owner,
      securityLevel: values.securityLevel,
      effectiveDate: toIsoDateParam(values.effectiveDate),
    };
    const processingMode: DocumentProcessingMode =
      values.processingMode === "ARCHIVE_ONLY" ? "ARCHIVE_ONLY" : "INDEX";
    const collected: FileOutcome[] = [];
    setUploading(true);
    setDone(0);
    setOutcomes([]);
    try {
      for (const item of queue) {
        const file = item.originFileObj as File | undefined;
        if (!file) continue;
        try {
          const result = await uploadDocumentAsync(file, opts, processingMode);
          if (result.legacy && result.legacyReceipt) {
            collected.push({
              uid: item.uid,
              name: item.name,
              status: "ok",
              detail: `${result.legacyReceipt.documentId} · ${result.legacyReceipt.chunks} chunks`,
              archived: false,
              processing: false,
            });
          } else if (result.receipt) {
            const processing = processingMode === "INDEX";
            // 同名文档提示（后端非阻断）：让用户知道库里已有一份同名的，
            // 想更新内容应该用「换版」而不是再传一份新的。
            const nameConflict = result.receipt.nameConflict;
            const conflictHint = nameConflict
              ? ` · ⚠ 库中已有同名文档 ${nameConflict.documentId}（如需更新请用「换版」）`
              : "";
            collected.push({
              uid: item.uid,
              name: item.name,
              status: "ok",
              detail:
                (processing
                  ? `${result.receipt.documentId} · 已归档，后台处理中`
                  : `${result.receipt.documentId} · 已归档（仅归档，未建索引）`) +
                conflictHint,
              archived: true,
              processing,
              nameConflictId: nameConflict?.documentId ?? null,
            });
          }
        } catch (error: unknown) {
          // 内容去重 409 = 该文件已在库 ⇒ 跳过（不是失败，重试无意义）
          const duplicate = isContentDuplicateError(error);
          collected.push({
            uid: item.uid,
            name: item.name,
            status: duplicate ? "skip" : "fail",
            detail: pickErrorMessage(error) ?? "上传失败",
            archived: false,
            processing: false,
          });
        }
        setDone((prev) => prev + 1);
        setOutcomes([...collected]);
      }
    } finally {
      setUploading(false);
    }
    const okOutcomes = collected.filter((item) => item.status === "ok");
    const okCount = okOutcomes.length;
    const skipped = collected.filter((item) => item.status === "skip").length;
    const failed = collected.filter((item) => item.status === "fail").length;
    const nameConflicts = collected.filter((item) => item.nameConflictId).length;
    if (failed === 0 && skipped === 0 && nameConflicts === 0) {
      // 全部成功、无同名提示：清空弹窗并关闭、刷新列表
      message.success(buildUploadSuccessToast(okOutcomes));
      reset();
      onUploaded();
    } else if (failed === 0) {
      // 有跳过项（内容已入库）或同名提示：**弹窗留着**让用户看清结果，
      // 只刷新列表。不能走 onUploaded —— 那个回调会关窗，用户看不到提示。
      message.warning(buildUploadSuccessToast(okOutcomes, skipped, nameConflicts));
      // 清空待传队列（没有失败项要重试）；结果行保留，用户能看到「为什么跳过 / 同名提示」
      setFiles([]);
      onPartiallyUploaded?.();
    } else {
      if (okCount > 0) {
        // 部分成功：弹窗留着给用户看/重试，但列表必须刷新（否则新文档“看不见”）
        onPartiallyUploaded?.();
      }
      // 跳过项**不**计入失败数，也不在「重试失败项」里（重试只会再拿一次 409）
      const skipPart = skipped > 0 ? ` / 跳过 ${skipped}` : "";
      message.warning(`完成：成功 ${okCount}${skipPart} / 失败 ${failed}（可只重试失败项）`);
    }
  };

  /**
   * 换版：单文件 → `POST /documents/{catalogId}/versions`。
   *
   * 换版只登记 PENDING 版本，解析 / 索引由后台 Worker 继续；失败时留在弹窗里
   * 展示后端文案（如同字节 409 会带当前版本标签），不静默、不关窗。
   */
  const runVersion = async (item: UploadFile) => {
    const mode = versionMode;
    const file = item.originFileObj as File | undefined;
    if (!mode || !file) return;
    const values = await form.validateFields();
    setUploading(true);
    setDone(0);
    setOutcomes([]);
    try {
      const receipt = await createDocumentVersion(mode.catalogId, file, {
        versionLabel: values.version || undefined,
        effectiveDate: toIsoDateParam(values.effectiveDate),
      });
      setDone(1);
      message.success(`v${receipt.versionNo} 已登记，后台处理中`);
      reset();
      onUploaded();
    } catch (error: unknown) {
      const detail = pickErrorMessage(error) ?? "换版失败";
      setOutcomes([
        {
          uid: item.uid,
          name: item.name,
          status: "fail",
          detail,
          archived: false,
          processing: false,
        },
      ]);
      message.error(detail);
    } finally {
      setUploading(false);
    }
  };

  const submit = async () => {
    const queue = files.filter((item) => item.originFileObj);
    if (queue.length === 0) {
      message.warning(versionMode ? "请选择要换版的文件" : "请选择要上传的文件");
      return;
    }
    if (versionMode) {
      if (queue.length > 1) {
        message.warning("换版一次只能上传一个文件");
        return;
      }
      await runVersion(queue[0]);
      return;
    }
    await runQueue(queue);
  };

  const retryFailed = async () => {
    const failedUids = new Set(
      outcomes.filter((item) => item.status === "fail").map((item) => item.uid),
    );
    const queue = files.filter((item) => failedUids.has(item.uid) && item.originFileObj);
    if (queue.length === 0) return;
    if (versionMode) {
      await runVersion(queue[0]);
      return;
    }
    await runQueue(queue);
  };

  const hasFailures = outcomes.some((item) => item.status === "fail");

  const modalTitle = versionMode
    ? `换版：${versionMode.documentName}（当前 ${versionMode.currentVersion ?? "无版本"}）`
    : "上传文档（支持批量，归档后后台处理）";
  const okText = hasFailures ? "重试失败项" : versionMode ? "确认换版" : "开始上传";

  return (
    <Modal
      title={modalTitle}
      open={open}
      onCancel={close}
      okText={okText}
      okButtonProps={{ disabled: !hasFailures && files.length === 0 }}
      onOk={() => void (hasFailures ? retryFailed() : submit())}
      confirmLoading={uploading}
      cancelText="关闭"
      width={720}
      destroyOnHidden
    >
      <Form form={form} layout="vertical" disabled={uploading}>
        <Form.Item label={versionMode ? "选择文件（单个）" : "选择文件（可多选 / 拖拽）"}>
          <Upload.Dragger
            multiple={!versionMode}
            accept={DOCUMENT_UPLOAD_ACCEPT}
            fileList={files}
            beforeUpload={(file) => {
              // rc-upload 给的是 RcFile（File 子类）；统一包成 UploadFile 并保留 originFileObj
              setFiles((prev) => [
                ...prev,
                {
                  uid: file.uid,
                  name: file.name,
                  status: "done",
                  originFileObj: file as File,
                } as UploadFile,
              ]);
              return false; // 阻止自动上传，由队列统一处理
            }}
            onRemove={(file) => setFiles((prev) => prev.filter((item) => item.uid !== file.uid))}
          >
            <p>
              <UploadOutlined />
            </p>
            <p>
              点击或拖拽上传 {DOCUMENT_UPLOAD_HINT} 文件
              {versionMode ? "（单个）" : "（可多选）"}
            </p>
          </Upload.Dragger>
        </Form.Item>
        {versionMode ? (
          <Space.Compact style={{ width: "100%" }}>
            <Form.Item name="version" label="版本标签（可选）" style={{ width: "50%" }}>
              <Input
                placeholder="如 v2.0（留空自动生成 v{新版本号}.0）"
                maxLength={VERSION_LABEL_MAX_LEN}
              />
            </Form.Item>
            <Form.Item name="effectiveDate" label="生效日期（可选）" style={{ width: "50%" }}>
              <DatePicker style={{ width: "100%" }} format="YYYY-MM-DD" />
            </Form.Item>
          </Space.Compact>
        ) : (
          <>
            <Space.Compact style={{ width: "100%" }}>
              <Form.Item name="documentType" label="文档类型" style={{ width: "50%" }}>
                <Select options={documentTypeOptions} />
              </Form.Item>
              <Form.Item name="securityLevel" label="安全级别" style={{ width: "50%" }}>
                <Select options={DOCUMENT_SECURITY_OPTIONS} />
              </Form.Item>
            </Space.Compact>
            <Space.Compact style={{ width: "100%" }}>
              <Form.Item name="version" label="版本（共用）" style={{ width: "50%" }}>
                <Input placeholder="v1.0" />
              </Form.Item>
              <Form.Item name="owner" label="Owner（共用）" style={{ width: "50%" }}>
                <Input placeholder="负责人" />
              </Form.Item>
            </Space.Compact>
            <Form.Item name="effectiveDate" label="生效日期（共用，可选）">
              <DatePicker style={{ width: "100%" }} format="YYYY-MM-DD" />
            </Form.Item>
            <Form.Item
              name="processingMode"
              label="处理方式"
              initialValue="INDEX"
              extra="「建知识索引」= 归档后由后台 Worker 解析并写入向量库；「仅归档」= 只留存原件，不建索引。"
            >
              <Radio.Group options={PROCESSING_MODE_OPTIONS} optionType="button" />
            </Form.Item>
          </>
        )}
      </Form>

      {uploading && (
        <Progress percent={Math.round((done / Math.max(files.length, 1)) * 100)} size="small" />
      )}
      {outcomes.length > 0 && (
        <List
          size="small"
          bordered
          dataSource={outcomes}
          style={{ marginTop: 8 }}
          renderItem={(item) => (
            <List.Item>
              <Space>
                <Tag
                  color={
                    item.status === "ok"
                      ? "success"
                      : item.status === "skip"
                        ? "default"
                        : "error"
                  }
                >
                  {item.status === "ok" ? "成功" : item.status === "skip" ? "跳过" : "失败"}
                </Tag>
                <span>{item.name}</span>
                <span style={{ color: "#888" }}>{item.detail}</span>
              </Space>
            </List.Item>
          )}
        />
      )}

      <Alert
        type="info"
        showIcon
        style={{ marginTop: 8 }}
        message={
          versionMode
            ? "换版只登记新版本，解析与索引在后台继续；成功后才切换为现行版本（当前版本在新版本发布前保持可检索）。"
            : "逐份串行上传；上传成功即完成归档，解析与索引在后台继续（可关闭弹窗）。重复内容会跳过（不会重复入库）。"
        }
      />
    </Modal>
  );
}
