/** 催货单管理页（feat/delivery-chase-closed-loop）。
 *
 * 与 `ProcurementRfqPage` 同构：列表 / 详情（行 + 决策时间线）/ 操作链
 * （validate → approve/reject → send / cancel）。admin-only（对外动作）。
 */

import { useCallback, useEffect, useState } from "react";
import {
  Button,
  Descriptions,
  Form,
  Input,
  Modal,
  Result,
  Space,
  Table,
  Tag,
  message,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { useTranslation } from "react-i18next";
import PageHeader from "../components/layout/PageHeader";
import { useAuthStore } from "../stores/authStore";
import { THBI_DATASOURCE_ID } from "../api/dataPermission";
import { useFeatureAccess } from "../hooks/useFeatureAccess";
import {
  decideChase,
  downloadChaseDraft,
  getChaseDraft,
  listChaseDrafts,
  sendChaseDraft,
  validateChaseDraft,
  type ChaseDecision,
  type ChaseDraft,
  type ChaseDraftDetail,
  type ChaseExportFormat,
  type ChaseLine,
} from "../api/procurementChase";

const STATUS_COLOR: Record<string, string> = {
  DRAFT: "default",
  VALIDATING: "processing",
  NEEDS_CORRECTION: "warning",
  PENDING_APPROVAL: "processing",
  READY_TO_SEND: "cyan",
  REJECTED: "error",
  CANCELLED: "default",
  SENDING: "processing",
  SENT: "success",
  FAILED: "error",
  CLOSED: "default",
};

const DECISION_COLOR: Record<string, string> = {
  SUBMIT: "processing",
  APPROVE: "success",
  REJECT: "error",
  CANCEL: "default",
  SEND: "cyan",
};

interface CreateFormValues {
  note: string;
}

/** 本页对应的确定性功能码（后端 `FEATURE_REQUIRED_CLASSES` 的键）。 */
const PROCUREMENT_CHASE_FEATURE = "procurement_chase";

/**
 * 三张表的局部横向滚动宽度（显式列宽合计，NAV-F02）。
 *
 * 390×844 实测：未设 `scroll.x` 时表格按最小内容宽 799px 撑开工作区
 * （工作区 scrollWidth 823 / clientWidth 390）。显式合计宽让表格在窄容器
 * 内**局部横滚**、桌面端铺满容器；不用 `max-content`（会永远按内容撑宽）。
 *
 * 列宽合计：
 * - ChaseDraft: 300+140+200+80+160+120+220 = 1220
 * - ChaseLine:  140+70+200+90+110+90+190 = 890
 * - ChaseDecision: 90+120+220+170 = 600
 */
const DRAFT_TABLE_SCROLL_X = 1220;
const LINE_TABLE_SCROLL_X = 890;
const DECISION_TABLE_SCROLL_X = 600;

/**
 * 展示口径（**列表与详情共用同一组函数** ⇒ 口径由结构保证，不靠人工对齐）。
 *
 * ⚠️ 入参刻意收窄成「展示所需的最小字段」而不是整张 `ChaseDraft`：
 * 列表行与详情草稿（`ChaseDraftDetail.draft`）都是 `ChaseDraft`，但本模块
 * 只依赖下面这几个字段 ⇒ 详情**不可能**绕开列表的口径另写一份。
 */

/** 业务单号（YYYYMMDD+4位）；存量行无 chaseNo ⇒ 回落内部 id 前 8 位。 */
interface ChaseNoDisplay {
  chaseDraftId: string;
  chaseNo: string | null;
}

function formatChaseNo(draft: ChaseNoDisplay): string {
  return draft.chaseNo ?? draft.chaseDraftId.slice(0, 8);
}

/** 供应商：名称（编码）；MDM 查不到名称 ⇒ 只显示编码。 */
interface SupplierDisplay {
  supplierCode: string;
  supplierName: string | null;
}

function formatSupplier(draft: SupplierDisplay): string {
  return draft.supplierName
    ? `${draft.supplierName}（${draft.supplierCode}）`
    : draft.supplierCode;
}

/** 批次号（P+年月日+时分秒+3位）；存量行无 requestNo ⇒ 回落旧的内部标识。 */
interface RequestNoDisplay {
  requestId: string;
  requestNo: string | null;
}

function formatRequestNo(draft: RequestNoDisplay): string {
  return draft.requestNo ?? draft.requestId;
}

export default function ProcurementChasePage() {
  const { t } = useTranslation();
  const user = useAuthStore((s) => s.user);
  const isAdmin = (user?.roles ?? []).includes("admin");
  // 表级可用性（fail-open：加载中/接口失败先放行，执行层 403 兜底）。
  const featureAccess = useFeatureAccess(THBI_DATASOURCE_ID);
  const chaseAllowed = featureAccess.isAllowed(PROCUREMENT_CHASE_FEATURE);
  const canLoad = !featureAccess.loading && chaseAllowed;
  const [drafts, setDrafts] = useState<ChaseDraft[]>([]);
  const [loading, setLoading] = useState(false);
  const [detail, setDetail] = useState<ChaseDraftDetail | null>(null);
  const [noteModal, setNoteModal] = useState<{
    title: string;
    action: () => Promise<void>;
  } | null>(null);
  const [noteForm] = Form.useForm<CreateFormValues>();

  const reload = useCallback(async () => {
    setLoading(true);
    try {
      setDrafts(await listChaseDrafts());
    } catch {
      // interceptor 已提示
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    if (!canLoad) return;
    void reload();
  }, [reload, canLoad]);

  const openDetail = useCallback(
    async (chaseDraftId: string) => {
      try {
        setDetail(await getChaseDraft(chaseDraftId));
      } catch {
        // interceptor 已提示
      }
    },
    [],
  );

  const runAction = useCallback(
    async (fn: () => Promise<unknown>, successText: string) => {
      try {
        await fn();
        void message.success(successText);
        setDetail(null);
        await reload();
      } catch {
        // interceptor 已提示
      }
    },
    [reload],
  );

  const askNote = useCallback(
    (title: string, action: (note: string) => Promise<void>) => {
      noteForm.resetFields();
      setNoteModal({
        title,
        action: async () => {
          const values = await noteForm.validateFields();
          await action(values.note ?? "");
        },
      });
    },
    [noteForm],
  );

  /**
   * 下载催货单（Excel 明细表 / Word 催货函）。
   *
   * 失败提示取服务端文案（两种错误包络兼容，解析在 api 层完成）；
   * 解析不出文案时才落回通用兜底 ⇒ 用户至少知道「下载失败」而不是静默无反应。
   */
  const handleExport = useCallback(
    async (chaseDraftId: string, format: ChaseExportFormat) => {
      try {
        await downloadChaseDraft(chaseDraftId, format);
        void message.success(t("chase.export.success"));
      } catch (error) {
        const text = error instanceof Error ? error.message : "";
        void message.error(text || t("chase.export.failed"));
      }
    },
    [t],
  );

  const lineColumns: ColumnsType<ChaseLine> = [
    { title: t("chase.line.poNo"), dataIndex: "poNo", width: 140 },
    { title: t("chase.line.poLine"), dataIndex: "poLine", width: 70 },
    {
      title: t("chase.line.material"),
      width: 200,
      render: (_, line) => line.materialDesc ?? line.materialCode ?? "—",
    },
    { title: t("chase.line.openQty"), dataIndex: "openQty", width: 90 },
    { title: t("chase.line.expectedDate"), dataIndex: "expectedDate", width: 110 },
    { title: t("chase.line.overdueDays"), dataIndex: "overdueDays", width: 90 },
    {
      title: t("chase.line.status"),
      width: 190,
      render: (_: unknown, line: ChaseLine) =>
        line.isDirty ? (
          <Tag color="red" data-testid="chase-line-dirty">
            {t("chase.line.dirty")}
          </Tag>
        ) : (
          <Tag color="green">{t("chase.line.normal")}</Tag>
        ),
    },
  ];

  const decisionColumns: ColumnsType<ChaseDecision> = [
    {
      title: t("chase.decision.decision"),
      dataIndex: "decision",
      width: 90,
      render: (value: string) => <Tag color={DECISION_COLOR[value] ?? "default"}>{value}</Tag>,
    },
    { title: t("chase.decision.actor"), dataIndex: "actor", width: 120 },
    { title: t("chase.decision.note"), dataIndex: "note", width: 220 },
    {
      title: t("chase.decision.decidedTime"),
      dataIndex: "decidedTime",
      width: 170,
      render: (value: string | null) => (value ? new Date(value).toLocaleString() : "—"),
    },
  ];

  const statusActions = detail ? detail.draft.status : null;
  // 欠交量异常的行（红色标识，要求重点核对）
  const dirtyLineCount = detail
    ? detail.lines.filter((line) => line.isDirty).length
    : 0;

  if (!chaseAllowed) {
    return (
      <div data-testid="feature-access-denied">
        <Result
          status="403"
          title={t("procurement.featureAccess.deniedTitle")}
          subTitle={t("procurement.featureAccess.deniedDescription")}
        />
      </div>
    );
  }

  return (
    <div>
      <PageHeader
        title={t("applicationDirectory.leaf.chase")}
        actions={
          <Button onClick={() => void reload()}>{t("common.refresh")}</Button>
        }
      />
      <Table<ChaseDraft>
        rowKey="chaseDraftId"
        size="small"
        loading={loading}
        dataSource={drafts}
        pagination={{ pageSize: 20 }}
        scroll={{ x: DRAFT_TABLE_SCROLL_X }}
        columns={[
          { title: t("chase.column.id"), dataIndex: "chaseNo", width: 300,
            render: (_: unknown, record: ChaseDraft) => formatChaseNo(record) },
          { title: t("chase.column.status"), dataIndex: "status", width: 140,
            render: (v: string) => <Tag color={STATUS_COLOR[v] ?? "default"}>{v}</Tag> },
          { title: t("chase.column.supplier"), dataIndex: "supplierCode", width: 200,
            render: (_: unknown, record: ChaseDraft) => formatSupplier(record) },
          { title: t("chase.column.lines"), dataIndex: "lineCount", width: 80 },
          { title: t("chase.column.request"), dataIndex: "requestNo", width: 160,
            render: (_: unknown, record: ChaseDraft) => formatRequestNo(record) },
          { title: t("chase.column.createdBy"), dataIndex: "createdBy", width: 120 },
          {
            title: t("common.actions"),
            width: 220,
            render: (_, record) => (
              <Space size={4} wrap>
                <Button
                  size="small"
                  onClick={() => void handleExport(record.chaseDraftId, "xlsx")}
                >
                  {t("chase.export.excel")}
                </Button>
                <Button
                  size="small"
                  onClick={() => void handleExport(record.chaseDraftId, "docx")}
                >
                  {t("chase.export.word")}
                </Button>
                <a onClick={() => void openDetail(record.chaseDraftId)}>
                  {t("chase.column.detail")}
                </a>
              </Space>
            ),
          },
        ]}
      />

      <Modal
        title={t("chase.detail.title")}
        open={detail !== null}
        onCancel={() => setDetail(null)}
        footer={
          isAdmin && detail ? (
            <Space wrap>
              {statusActions === "DRAFT" && (
                <Button
                  type="primary"
                  onClick={() =>
                    void runAction(
                      () => validateChaseDraft(detail.draft.chaseDraftId),
                      t("chase.action.validated"),
                    )
                  }
                >
                  {t("chase.action.validate")}
                </Button>
              )}
              {statusActions === "PENDING_APPROVAL" && (
                <>
                  <Button
                    type="primary"
                    onClick={() =>
                      void runAction(
                        () => decideChase(detail.draft.chaseDraftId, "approve"),
                        t("chase.action.approved"),
                      )
                    }
                  >
                    {t("chase.action.approve")}
                  </Button>
                  <Button
                    danger
                    onClick={() =>
                      askNote(t("chase.action.reject"), (note) =>
                        runAction(
                          () => decideChase(detail.draft.chaseDraftId, "reject", note),
                          t("chase.action.rejected"),
                        ),
                      )
                    }
                  >
                    {t("chase.action.reject")}
                  </Button>
                </>
              )}
              {statusActions === "READY_TO_SEND" && (
                <>
                  <Button
                    type="primary"
                    onClick={() =>
                      void runAction(
                        () => sendChaseDraft(detail.draft.chaseDraftId),
                        t("chase.action.sent"),
                      )
                    }
                  >
                    {t("chase.action.send")}
                  </Button>
                  <Button
                    onClick={() =>
                      askNote(t("chase.action.cancel"), (note) =>
                        runAction(
                          () => decideChase(detail.draft.chaseDraftId, "cancel", note),
                          t("chase.action.cancelled"),
                        ),
                      )
                    }
                  >
                    {t("chase.action.cancel")}
                  </Button>
                </>
              )}
            </Space>
          ) : null
        }
        width={900}
      >
        {detail && (
          <>
            <Descriptions
              size="small"
              column={{ xs: 1, sm: 2, md: 2, lg: 2, xl: 2, xxl: 2 }}
              bordered
            >
              <Descriptions.Item label={t("chase.detail.status")}>
                <Tag color={STATUS_COLOR[detail.draft.status] ?? "default"}>
                  {detail.draft.status}
                </Tag>
              </Descriptions.Item>
              <Descriptions.Item label={t("chase.detail.chaseNo")}>
                {formatChaseNo(detail.draft)}
              </Descriptions.Item>
              <Descriptions.Item label={t("chase.detail.supplier")}>
                {formatSupplier(detail.draft)}
              </Descriptions.Item>
              <Descriptions.Item label={t("chase.detail.deadline")}>
                {new Date(detail.draft.expectedReplyDeadline).toLocaleString()}
              </Descriptions.Item>
              <Descriptions.Item label={t("chase.detail.request")}>
                {formatRequestNo(detail.draft)}
              </Descriptions.Item>
            </Descriptions>
            <h4 style={{ marginTop: 16 }}>
              {t("chase.detail.lines")}
              {dirtyLineCount > 0 && (
                <Tag color="red" style={{ marginLeft: 8 }}>
                  {t("chase.detail.dirtyLines", { count: String(dirtyLineCount) })}
                </Tag>
              )}
            </h4>
            <Table<ChaseLine>
              rowKey={(line) => `${line.poNo}-${line.poLine}`}
              size="small"
              pagination={false}
              scroll={{ x: LINE_TABLE_SCROLL_X }}
              dataSource={detail.lines}
              columns={lineColumns}
            />
            <h4 style={{ marginTop: 16 }}>{t("chase.detail.decisions")}</h4>
            <Table<ChaseDecision>
              rowKey={(d) => `${d.decision}-${d.decidedTime}`}
              size="small"
              pagination={false}
              scroll={{ x: DECISION_TABLE_SCROLL_X }}
              dataSource={detail.decisions}
              columns={decisionColumns}
            />
          </>
        )}
      </Modal>

      <Modal
        title={noteModal?.title}
        open={noteModal !== null}
        onCancel={() => setNoteModal(null)}
        onOk={async () => {
          if (!noteModal) return;
          try {
            await noteModal.action();
            void message.success(t("chase.action.done"));
            setNoteModal(null);
            setDetail(null);
            await reload();
          } catch {
            // interceptor 已提示
          }
        }}
      >
        <Form form={noteForm} layout="vertical">
          <Form.Item name="note" label={t("chase.action.note")}>
            <Input.TextArea rows={3} maxLength={2000} />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}

