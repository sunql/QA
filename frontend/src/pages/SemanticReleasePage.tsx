/** G1：语义发布管理页（编译器设计稿 §8 的前端缺口）。
 *
 * 为什么要有这一页：发布/激活/回滚此前只能走 API 或脚本——运维看不到校验详情、
 * 点不了回滚。本页把「草稿→校验→激活→归档→回滚」搬进浏览器。
 *
 * 口径（与后端一致）：
 * - 整组接口 **admin-only**（后端 `requireAdmin`）；非 admin 只读展示列表，隐藏写操作；
 * - `DRAFT` 允许带 **blockers** 落库（评审要看被拦下的内容），但**激活**时阻断项
 *   非空会被后端拒绝——页面上激活前显式提示；
 * - 回滚是**副本式**：要填一个**新**版本号（不复用旧号）。
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  Alert,
  Button,
  Card,
  Descriptions,
  Drawer,
  Empty,
  Form,
  Input,
  Modal,
  Popconfirm,
  Select,
  Space,
  Table,
  Tag,
  Typography,
  message,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { useTranslation } from "../i18n";
import PageHeader from "../components/layout/PageHeader";
import { useAuthStore } from "../stores/authStore";
import {
  listKnowledgeDrafts,
  type KnowledgeDraftGroup,
} from "../api/knowledgeDrafts";
import { AppNavLink } from "../components/AppNavLink";
import { buildDraftManagementPath } from "../utils/draftLinks";
import {
  activateSemanticRelease,
  archiveSemanticRelease,
  createSemanticReleaseDraft,
  getSemanticRelease,
  listSemanticReleaseChecks,
  listSemanticReleases,
  rollbackSemanticRelease,
  validateSemanticRelease,
  type SemanticReleaseCheck,
  type SemanticReleaseSnapshot,
  type SemanticReleaseSummary,
} from "../api/semanticRelease";

const { Text, Paragraph } = Typography;

const STATUS_COLOR: Record<string, string> = {
  DRAFT: "default",
  ACTIVE: "success",
  ARCHIVED: "processing",
};
const SEVERITY_COLOR: Record<string, string> = {
  ERROR: "error",
  WARNING: "warning",
  INFO: "default",
};
const RESULT_COLOR: Record<string, string> = {
  PASS: "success",
  FAIL: "error",
  SKIPPED: "default",
};

function errorStatusOf(error: unknown): number {
  const candidate = error as { status?: unknown } | undefined;
  return typeof candidate?.status === "number" ? candidate.status : 0;
}

function errorMessageOf(error: unknown): string {
  const candidate = error as { message?: unknown } | undefined;
  return typeof candidate?.message === "string" && candidate.message
    ? candidate.message
    : "请求失败";
}

function describeDetailError(
  error: { status: number; message: string },
  t: (key: string, vars?: Record<string, string | number>) => string,
): string {
  if (error.status === 404) return t("semanticRelease.versionNotFound");
  if (error.status === 403) return t("semanticRelease.pageForbidden");
  if (error.status === 0) return t("semanticRelease.pageNetwork");
  return t("semanticRelease.detailLoadFailed", { message: error.message });
}

export default function SemanticReleasePage() {
  const { t } = useTranslation();
  const user = useAuthStore((state) => state.user);
  const isAdmin = (user?.roles ?? []).includes("admin");

  const [rows, setRows] = useState<SemanticReleaseSummary[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [statusFilter, setStatusFilter] = useState<string | undefined>();
  const [domainFilter, setDomainFilter] = useState("");
  const [page, setPage] = useState({ current: 1, pageSize: 20 });

  const [detail, setDetail] = useState<SemanticReleaseSnapshot | null>(null);
  const [checks, setChecks] = useState<SemanticReleaseCheck[]>([]);
  const [checksLoading, setChecksLoading] = useState(false);
  const [busyId, setBusyId] = useState<number | null>(null);
  const [listError, setListError] = useState<{ status: number; message: string } | null>(null);
  const [detailError, setDetailError] = useState<{ status: number; message: string } | null>(null);
  const [sourceDrafts, setSourceDrafts] = useState<KnowledgeDraftGroup[] | null>(null);
  const [sourceLoading, setSourceLoading] = useState(false);
  const [sourceError, setSourceError] = useState("");
  const detailSeq = useRef(0);
  const [searchParams, setSearchParams] = useSearchParams();
  const releaseIdParam = searchParams.get("releaseId");

  const [createOpen, setCreateOpen] = useState(false);
  const [createForm] = Form.useForm();
  const [rollbackTarget, setRollbackTarget] = useState<SemanticReleaseSummary | null>(null);
  const [rollbackForm] = Form.useForm();

  const load = useCallback(async () => {
    setLoading(true);
    setListError(null);
    try {
      const result = await listSemanticReleases({
        status: statusFilter,
        domainCode: domainFilter.trim() || undefined,
        limit: page.pageSize,
        offset: (page.current - 1) * page.pageSize,
      });
      setRows(result.rows);
      setTotal(result.total);
    } catch (caught: unknown) {
      setListError({ status: errorStatusOf(caught), message: errorMessageOf(caught) });
    } finally {
      setLoading(false);
    }
  }, [statusFilter, domainFilter, page]);

  useEffect(() => {
    void load();
  }, [load]);

  const syncReleaseParam = useCallback(
    (releaseId: number | null) => {
      setSearchParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          if (releaseId == null) next.delete("releaseId");
          else next.set("releaseId", String(releaseId));
          return next;
        },
        { replace: true },
      );
    },
    [setSearchParams],
  );

  const openDetail = useCallback(
    async (id: number, options?: { syncUrl?: boolean }) => {
      const seq = ++detailSeq.current;
      setChecksLoading(true);
      setDetailError(null);
      if (options?.syncUrl !== false) syncReleaseParam(id);
      try {
        const [snapshot, checkPage] = await Promise.all([
          getSemanticRelease(id),
          listSemanticReleaseChecks(id),
        ]);
        if (seq !== detailSeq.current) return;
        setDetail(snapshot);
        setChecks(checkPage.rows);
      } catch (caught: unknown) {
        if (seq !== detailSeq.current) return;
        setDetail(null);
        setChecks([]);
        setDetailError({ status: errorStatusOf(caught), message: errorMessageOf(caught) });
      } finally {
        if (seq === detailSeq.current) setChecksLoading(false);
      }
    },
    [syncReleaseParam],
  );

  const closeDetail = useCallback(() => {
    detailSeq.current += 1;
    setDetail(null);
    setChecks([]);
    setDetailError(null);
    syncReleaseParam(null);
  }, [syncReleaseParam]);

  // ?releaseId= 深链：不依赖当前列表页，直接加载详情抽屉
  useEffect(() => {
    if (!releaseIdParam) return;
    const parsed = Number(releaseIdParam);
    if (!Number.isInteger(parsed) || parsed < 1) return;
    if (detail?.id === parsed) return;
    void openDetail(parsed, { syncUrl: false });
  }, [releaseIdParam, detail?.id, openDetail]);

  // 来源草稿反查（C5 草稿管理）：只读列表 + releaseId 精确过滤，不触发任何发布写面
  useEffect(() => {
    if (!detail) {
      setSourceDrafts(null);
      setSourceError("");
      setSourceLoading(false);
      return;
    }
    const controller = new AbortController();
    const releaseId = detail.id;
    setSourceLoading(true);
    setSourceError("");
    setSourceDrafts(null);
    listKnowledgeDrafts({
      releaseId,
      limit: 200,
      signal: controller.signal,
      silentErrors: true,
    })
      .then((result) => {
        if (controller.signal.aborted) return;
        setSourceDrafts(Array.isArray(result) ? result : []);
      })
      .catch((caught: unknown) => {
        if (controller.signal.aborted) return;
        setSourceError(errorMessageOf(caught));
      })
      .finally(() => {
        if (!controller.signal.aborted) setSourceLoading(false);
      });
    return () => controller.abort();
  }, [detail]);

  const runOperation = async (id: number, action: () => Promise<{ warnings: string[]; blockers: string[] }>) => {
    setBusyId(id);
    try {
      const result = await action();
      const warn = result.warnings.length;
      message.success(
        warn ? t("semanticRelease.opSuccessWithWarnings", { count: warn }) : t("semanticRelease.opSuccess"),
      );
      void load();
      if (detail?.id === id) void openDetail(id, { syncUrl: false });
    } catch {
      // interceptor 已提示（阻断项非空时后端返回 409/422，详情在错误里）
    } finally {
      setBusyId(null);
    }
  };

  const columns: ColumnsType<SemanticReleaseSummary> = [
    { title: t("semanticRelease.version"), dataIndex: "version", width: 190 },
    {
      title: t("semanticRelease.domain"),
      dataIndex: "domainCode",
      width: 130,
      render: (value: string | null) => value ?? t("semanticRelease.globalScope"),
    },
    {
      title: t("semanticRelease.status"),
      dataIndex: "status",
      width: 100,
      render: (value: string) => <Tag color={STATUS_COLOR[value] ?? "default"}>{value}</Tag>,
    },
    { title: t("semanticRelease.schemaVersion"), dataIndex: "schemaVersion", width: 110 },
    {
      title: t("semanticRelease.manifestHash"),
      dataIndex: "manifestHash",
      width: 140,
      render: (value: string) => <Text code>{String(value).slice(0, 12)}…</Text>,
    },
    { title: t("semanticRelease.activatedTime"), dataIndex: "activatedTime", width: 180, render: (value: string | null) => value ?? "—" },
    {
      title: t("semanticRelease.actions"),
      width: 300,
      render: (_, record) => (
        <Space wrap>
          <Button size="small" onClick={() => void openDetail(record.id)}>
            {t("semanticRelease.detail")}
          </Button>
          {isAdmin && record.status === "DRAFT" && (
            <>
              <Button
                size="small"
                loading={busyId === record.id}
                onClick={() => void runOperation(record.id, () => validateSemanticRelease(record.id))}
              >
                {t("semanticRelease.validate")}
              </Button>
              <Popconfirm
                title={t("semanticRelease.activateConfirm")}
                onConfirm={() => void runOperation(record.id, () => activateSemanticRelease(record.id))}
              >
                <Button size="small" type="primary" loading={busyId === record.id}>
                  {t("semanticRelease.activate")}
                </Button>
              </Popconfirm>
            </>
          )}
          {isAdmin && record.status === "ACTIVE" && (
            <Popconfirm
              title={t("semanticRelease.archiveConfirm")}
              onConfirm={() => void runOperation(record.id, () => archiveSemanticRelease(record.id))}
            >
              <Button size="small" loading={busyId === record.id}>
                {t("semanticRelease.archive")}
              </Button>
            </Popconfirm>
          )}
          {isAdmin && (
            <Button size="small" onClick={() => setRollbackTarget(record)}>
              {t("semanticRelease.rollback")}
            </Button>
          )}
        </Space>
      ),
    },
  ];

  const checkColumns: ColumnsType<SemanticReleaseCheck> = [
    { title: t("semanticRelease.checkCode"), dataIndex: "checkCode", width: 240 },
    {
      title: t("semanticRelease.severity"),
      dataIndex: "severity",
      width: 110,
      render: (value: string) => <Tag color={SEVERITY_COLOR[value] ?? "default"}>{value}</Tag>,
    },
    {
      title: t("semanticRelease.result"),
      dataIndex: "result",
      width: 110,
      render: (value: string) => <Tag color={RESULT_COLOR[value] ?? "default"}>{value}</Tag>,
    },
    {
      title: t("semanticRelease.checkDetail"),
      dataIndex: "detail",
      render: (value: Record<string, unknown> | null) =>
        value ? <Text code>{JSON.stringify(value).slice(0, 160)}</Text> : "—",
    },
  ];

  return (
    <div>
      <PageHeader title={t("semanticRelease.title")} />
      {!isAdmin && (
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 12 }}
          message={t("semanticRelease.adminOnly")}
        />
      )}
      {listError && (
        <Alert
          type="error"
          showIcon
          data-testid="semantic-release-list-error"
          style={{ marginBottom: 12 }}
          message={
            listError.status === 403
              ? t("semanticRelease.pageForbidden")
              : listError.status === 404
                ? t("semanticRelease.pageClosed")
                : listError.status === 0
                  ? t("semanticRelease.pageNetwork")
                  : t("semanticRelease.pageLoadFailed")
          }
          description={
            listError.status !== 403 && listError.status !== 404
              ? listError.message
              : undefined
          }
          action={
            <Button size="small" onClick={() => void load()}>
              {t("common.refresh")}
            </Button>
          }
        />
      )}
      {detailError && !detail && (
        <Alert
          type="error"
          showIcon
          data-testid="semantic-release-detail-error"
          style={{ marginBottom: 12 }}
          message={describeDetailError(detailError, t)}
          action={
            <Button
              size="small"
              onClick={() => {
                const parsed = Number(releaseIdParam);
                if (Number.isInteger(parsed) && parsed > 0) void openDetail(parsed, { syncUrl: false });
              }}
            >
              {t("common.refresh")}
            </Button>
          }
        />
      )}
      <Card size="small" style={{ marginBottom: 16 }}>
        <Space wrap>
          <Select
            allowClear
            style={{ width: 160 }}
            placeholder={t("semanticRelease.status")}
            value={statusFilter}
            onChange={(value) => {
              setStatusFilter(value);
              setPage((prev) => ({ ...prev, current: 1 }));
            }}
            options={["DRAFT", "ACTIVE", "ARCHIVED"].map((value) => ({ value, label: value }))}
          />
          <Input
            style={{ width: 200 }}
            placeholder={t("semanticRelease.domainPlaceholder")}
            value={domainFilter}
            onChange={(event) => {
              setDomainFilter(event.target.value);
              setPage((prev) => ({ ...prev, current: 1 }));
            }}
          />
          <Button onClick={() => void load()}>{t("common.refresh")}</Button>
          {isAdmin && (
            <Button type="primary" onClick={() => setCreateOpen(true)}>
              {t("semanticRelease.createDraft")}
            </Button>
          )}
        </Space>
      </Card>

      <Table
        rowKey="id"
        loading={loading}
        dataSource={rows}
        columns={columns}
        pagination={{
          current: page.current,
          pageSize: page.pageSize,
          total,
          showSizeChanger: true,
          pageSizeOptions: ["10", "20", "50"],
          showTotal: (count) => t("common.totalItems", { total: count }),
          onChange: (current, pageSize) => setPage({ current, pageSize }),
        }}
      />

      <Drawer
        title={detail ? `${detail.version} · ${detail.status}` : t("semanticRelease.detail")}
        open={detail !== null}
        width={760}
        onClose={closeDetail}
      >
        {detail && (
          <Space direction="vertical" size="middle" style={{ width: "100%" }}>
            <Descriptions size="small" column={2} bordered>
              <Descriptions.Item label={t("semanticRelease.domain")}>
                {detail.domainCode ?? t("semanticRelease.globalScope")}
              </Descriptions.Item>
              <Descriptions.Item label={t("semanticRelease.schemaVersion")}>
                {detail.schemaVersion}
              </Descriptions.Item>
              <Descriptions.Item label={t("semanticRelease.manifestHash")} span={2}>
                <Text code>{detail.manifestHash}</Text>
              </Descriptions.Item>
              <Descriptions.Item label={t("semanticRelease.activatedTime")}>
                {detail.activatedTime ?? "—"}
              </Descriptions.Item>
              <Descriptions.Item label={t("semanticRelease.createdBy")}>
                {detail.createdBy ?? "—"}
              </Descriptions.Item>
            </Descriptions>
            <Card size="small" title={t("semanticRelease.sourceDraft")} data-testid="semantic-release-source-draft">
              {sourceLoading ? (
                <Alert type="info" showIcon message={t("semanticRelease.loading")} />
              ) : sourceError ? (
                <Alert
                  type="warning"
                  showIcon
                  message={t("semanticRelease.sourceDraftLookupFailed")}
                  description={sourceError}
                />
              ) : sourceDrafts && sourceDrafts.length > 0 ? (
                <Space direction="vertical" size={6} style={{ width: "100%" }}>
                  {sourceDrafts.length > 1 && (
                    <Alert
                      type="warning"
                      showIcon
                      message={t("semanticRelease.sourceDraftMultiple")}
                    />
                  )}
                  {sourceDrafts.map((draft) => (
                    <Space key={draft.draftKey} wrap>
                      <Text code>{draft.draftKey}</Text>
                      <Tag>{draft.status}</Tag>
                      <AppNavLink
                        to={buildDraftManagementPath(draft.draftKey)}
                        testId={`semantic-release-open-draft-${draft.draftKey}`}
                      >
                        {t("semanticRelease.openDraftManagement")}
                      </AppNavLink>
                    </Space>
                  ))}
                </Space>
              ) : (
                <Empty
                  image={Empty.PRESENTED_IMAGE_SIMPLE}
                  description={t("semanticRelease.sourceDraftEmpty")}
                />
              )}
            </Card>
            <Card size="small" title={t("semanticRelease.manifestSummary")}>
              <Paragraph>
                {Object.keys(detail.manifest ?? {})
                  .map((key) => `${key}: ${Array.isArray((detail.manifest as Record<string, unknown>)[key]) ? ((detail.manifest as Record<string, unknown>)[key] as unknown[]).length : typeof (detail.manifest as Record<string, unknown>)[key]}`)
                  .join(" · ")}
              </Paragraph>
            </Card>
            <Card size="small" title={t("semanticRelease.checks")} loading={checksLoading}>
              {checks.length === 0 ? (
                <Empty description={t("semanticRelease.noChecks")} />
              ) : (
                <Table
                  rowKey="id"
                  size="small"
                  dataSource={checks}
                  columns={checkColumns}
                  pagination={{ pageSize: 10 }}
                />
              )}
            </Card>
          </Space>
        )}
      </Drawer>

      <Modal
        title={t("semanticRelease.createDraft")}
        open={createOpen}
        onCancel={() => setCreateOpen(false)}
        onOk={async () => {
          const values = await createForm.validateFields();
          try {
            const result = await createSemanticReleaseDraft(values);
            const blockers = result.blockers.length;
            message[blockers ? "warning" : "success"](
              blockers
                ? t("semanticRelease.draftWithBlockers", { count: blockers })
                : t("semanticRelease.opSuccess"),
            );
            setCreateOpen(false);
            createForm.resetFields();
            void load();
          } catch {
            // interceptor 已提示
          }
        }}
        destroyOnHidden
      >
        <Form form={createForm} layout="vertical">
          <Form.Item
            name="version"
            label={t("semanticRelease.version")}
            rules={[{ required: true, message: t("semanticRelease.versionRequired") }]}
            extra={t("semanticRelease.versionHint")}
          >
            <Input placeholder="2026.11.22-1" />
          </Form.Item>
          <Form.Item name="domainCode" label={t("semanticRelease.domain")} extra={t("semanticRelease.domainHint")}>
            <Input placeholder="PROCUREMENT" />
          </Form.Item>
          <Form.Item name="note" label={t("semanticRelease.note")}>
            <Input.TextArea rows={2} />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title={t("semanticRelease.rollbackTitle", { version: rollbackTarget?.version ?? "" })}
        open={rollbackTarget !== null}
        onCancel={() => setRollbackTarget(null)}
        onOk={async () => {
          if (!rollbackTarget) return;
          const values = await rollbackForm.validateFields();
          const target = rollbackTarget;
          setRollbackTarget(null);
          rollbackForm.resetFields();
          await runOperation(target.id, () =>
            rollbackSemanticRelease(target.id, values),
          );
        }}
        destroyOnHidden
      >
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 12 }}
          message={t("semanticRelease.rollbackExplain")}
        />
        <Form form={rollbackForm} layout="vertical">
          <Form.Item
            name="version"
            label={t("semanticRelease.newVersion")}
            rules={[{ required: true, message: t("semanticRelease.versionRequired") }]}
            extra={t("semanticRelease.rollbackVersionHint")}
          >
            <Input placeholder="2026.11.22-rb1" />
          </Form.Item>
          <Form.Item name="note" label={t("semanticRelease.note")}>
            <Input.TextArea rows={2} />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
