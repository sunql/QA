/** 解析块抽屉（批 2a）。
 *
 * 轻对照视图：打开时先解析「现行版本」（DocumentRead 未透出 versionId ⇒ 走
 * `GET /documents/{catalogId}/versions` 取第一条 PUBLISHED），再拉 run 清单与
 * 最新 READY run 的块列表；admin 额外可「修正 / 确认」，CAS 冲突（409）显示
 * 后端文案并自动刷新列表。
 */

import { useCallback, useEffect, useState } from "react";
import { Button, Drawer, Input, Modal, Select, Space, Table, Tag, Typography, message } from "antd";
import type { ColumnsType } from "antd/es/table";
import { ReloadOutlined } from "@ant-design/icons";
import {
  listDocumentVersions,
  listParseBlocks,
  listParseRuns,
  pickErrorMessage,
  reviewParseBlock,
  type BlockReviewAction,
  type BlockReviewStatus,
  type ParseBlockRow,
  type ParseRunRow,
} from "../../api/document";
import { useAuthStore } from "../../stores/authStore";
import { REVIEW_STATUS_TAG, RUN_STATUS_TAG, formatLocator } from "../../utils/documentParseDisplay";

/** 每页块数（后端上限 100）。 */
const BLOCK_PAGE_LIMIT = 50;
/** 修正文本 / 原文对照的最大展示高度。 */
const ORIGINAL_TEXT_MAX_HEIGHT = 96;

export interface DocumentParseDrawerProps {
  open: boolean;
  /** 目标文档目录 id；null = 未选择（不发请求）。 */
  catalogId: number | null;
  /** 显式版本 id；缺省时抽屉自行解析最新 PUBLISHED 版本。 */
  versionId?: number | null;
  /** 文档名称（抽屉标题用）。 */
  documentName?: string | null;
  onClose: () => void;
}

/** 「最新现行版本」= version_no 降序里第一条 PUBLISHED；没有则 null。 */
async function resolvePublishedVersion(catalogId: number): Promise<number | null> {
  const rows = await listDocumentVersions(catalogId);
  const published = rows.find((row) => row.status === "PUBLISHED");
  return published?.id ?? null;
}

export default function DocumentParseDrawer({
  open,
  catalogId,
  versionId,
  documentName,
  onClose,
}: DocumentParseDrawerProps) {
  const user = useAuthStore((s) => s.user);
  const isAdmin = (user?.roles ?? []).includes("admin");

  const [runs, setRuns] = useState<ParseRunRow[]>([]);
  const [runMeta, setRunMeta] = useState<ParseRunRow | null>(null);
  const [blocks, setBlocks] = useState<ParseBlockRow[]>([]);
  const [nextCursor, setNextCursor] = useState<number | null>(null);
  const [selectedRunId, setSelectedRunId] = useState<number | null>(null);
  const [resolvedVersionId, setResolvedVersionId] = useState<number | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [noPublishedVersion, setNoPublishedVersion] = useState(false);
  const [correcting, setCorrecting] = useState<ParseBlockRow | null>(null);
  const [correctionText, setCorrectionText] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const loadAll = useCallback(async (): Promise<void> => {
    if (catalogId == null) return;
    setLoading(true);
    try {
      const vid = versionId ?? (await resolvePublishedVersion(catalogId));
      setResolvedVersionId(vid);
      setNoPublishedVersion(vid == null);
      if (vid == null) {
        setRuns([]);
        setBlocks([]);
        setNextCursor(null);
        setRunMeta(null);
        return;
      }
      const runRows = await listParseRuns(catalogId, vid);
      setRuns(runRows);
      const defaultRun = runRows.find((row) => row.qualityStatus === "READY") ?? null;
      if (defaultRun == null) {
        setSelectedRunId(null);
        setRunMeta(null);
        setBlocks([]);
        setNextCursor(null);
        return;
      }
      const page = await listParseBlocks(catalogId, vid, {
        runId: defaultRun.id,
        limit: BLOCK_PAGE_LIMIT,
      });
      setSelectedRunId(page.run.id);
      setRunMeta(page.run);
      setBlocks(page.blocks);
      setNextCursor(page.nextCursor);
    } catch (error: unknown) {
      void message.error(pickErrorMessage(error) ?? "加载解析产物失败");
    } finally {
      setLoading(false);
    }
  }, [catalogId, versionId]);

  useEffect(() => {
    if (!open) return;
    setRuns([]);
    setBlocks([]);
    setNextCursor(null);
    setRunMeta(null);
    setSelectedRunId(null);
    setNoPublishedVersion(false);
    setCorrecting(null);
    void loadAll();
  }, [open, loadAll]);

  /** 刷新当前 run 的块列表；返回刷新后的块（供复核失败后同步弹窗快照）。 */
  const reloadBlocks = useCallback(async (): Promise<ParseBlockRow[] | null> => {
    if (catalogId == null || resolvedVersionId == null || selectedRunId == null) return null;
    try {
      const page = await listParseBlocks(catalogId, resolvedVersionId, {
        runId: selectedRunId,
        limit: BLOCK_PAGE_LIMIT,
      });
      setRunMeta(page.run);
      setBlocks(page.blocks);
      setNextCursor(page.nextCursor);
      return page.blocks;
    } catch (error: unknown) {
      void message.error(pickErrorMessage(error) ?? "刷新解析块失败");
      return null;
    }
  }, [catalogId, resolvedVersionId, selectedRunId]);

  const loadMore = async (): Promise<void> => {
    if (
      catalogId == null ||
      resolvedVersionId == null ||
      selectedRunId == null ||
      nextCursor == null
    ) {
      return;
    }
    setLoadingMore(true);
    try {
      const page = await listParseBlocks(catalogId, resolvedVersionId, {
        runId: selectedRunId,
        cursor: nextCursor,
        limit: BLOCK_PAGE_LIMIT,
      });
      // 不可变拼接：续页追加，不覆盖已加载块
      setBlocks((prev) => [...prev, ...page.blocks]);
      setNextCursor(page.nextCursor);
    } catch (error: unknown) {
      void message.error(pickErrorMessage(error) ?? "加载更多解析块失败");
    } finally {
      setLoadingMore(false);
    }
  };

  const handleRunChange = async (runId: number): Promise<void> => {
    if (catalogId == null || resolvedVersionId == null) return;
    setSelectedRunId(runId);
    setLoading(true);
    try {
      const page = await listParseBlocks(catalogId, resolvedVersionId, {
        runId,
        limit: BLOCK_PAGE_LIMIT,
      });
      setRunMeta(page.run);
      setBlocks(page.blocks);
      setNextCursor(page.nextCursor);
    } catch (error: unknown) {
      setBlocks([]);
      setNextCursor(null);
      void message.error(pickErrorMessage(error) ?? "加载解析块失败");
    } finally {
      setLoading(false);
    }
  };

  const submitReview = async (
    block: ParseBlockRow,
    action: BlockReviewAction,
    correctedText?: string,
  ): Promise<void> => {
    if (catalogId == null || resolvedVersionId == null) return;
    setSubmitting(true);
    let failed = false;
    try {
      await reviewParseBlock(catalogId, resolvedVersionId, block.blockId, {
        action,
        correctedText,
        expectedRevision: block.revision,
      });
      void message.success(action === "CONFIRM" ? "已确认该解析块" : "已修正该解析块");
      setCorrecting(null);
    } catch (error: unknown) {
      // 409 CAS 冲突 / 422 校验：展示后端文案，绝不静默
      failed = true;
      void message.error(pickErrorMessage(error) ?? "复核失败，请刷新后重试");
    } finally {
      setSubmitting(false);
      // 成功与失败都刷新：409 后拿到他人修订的最新 revision
      const freshBlocks = await reloadBlocks();
      if (action === "CORRECT" && failed) {
        // 「请刷新后重试」必须原地可用：把弹窗快照同步到刷新后的行，
        // 否则旧 revision 原样重试会永远 409。刷新后找不到该块（不在首屏）
        // ⇒ 关闭弹窗，让列表中的最新行驱动重试。
        const freshRow =
          freshBlocks?.find((row) => row.blockId === block.blockId) ?? null;
        setCorrecting(freshRow);
        setCorrectionText(freshRow?.text ?? "");
      }
    }
  };

  const handleCorrectionSubmit = async (): Promise<void> => {
    if (correcting == null) return;
    const trimmed = correctionText.trim();
    if (!trimmed) {
      void message.error("修正文本不能为空");
      return;
    }
    await submitReview(correcting, "CORRECT", trimmed);
  };

  const columns: ColumnsType<ParseBlockRow> = [
    { title: "块号", dataIndex: "blockNo", width: 70 },
    {
      title: "定位",
      key: "locator",
      width: 200,
      render: (_: unknown, row: ParseBlockRow) => formatLocator(row.locator),
    },
    {
      title: "文本",
      dataIndex: "text",
      render: (value: string, row: ParseBlockRow) => (
        <div>
          <Typography.Text>{value}</Typography.Text>
          {row.reviewStatus === "CORRECTED" && row.originalText !== value ? (
            <div style={{ color: "#999", fontSize: 12, maxHeight: ORIGINAL_TEXT_MAX_HEIGHT, overflow: "auto" }}>
              原文：{row.originalText}
            </div>
          ) : null}
        </div>
      ),
    },
    {
      title: "复核",
      dataIndex: "reviewStatus",
      width: 120,
      render: (status: BlockReviewStatus) => {
        const tag = REVIEW_STATUS_TAG[status] ?? { color: "default", label: status };
        return <Tag color={tag.color}>{tag.label}</Tag>;
      },
    },
  ];

  const adminColumn: ColumnsType<ParseBlockRow>[number] = {
    title: "操作",
    key: "actions",
    width: 150,
    render: (_: unknown, row: ParseBlockRow) => (
      <Space>
        <Button
          size="small"
          disabled={submitting}
          onClick={() => {
            setCorrecting(row);
            setCorrectionText(row.text);
          }}
        >
          修正
        </Button>
        {/* 提交中禁用：后端行锁只护 CORRECT，双击 CONFIRM 会写两条审计 */}
        <Button
          size="small"
          loading={submitting}
          disabled={submitting}
          onClick={() => void submitReview(row, "CONFIRM")}
        >
          确认
        </Button>
      </Space>
    ),
  };
  const allColumns: ColumnsType<ParseBlockRow> = isAdmin
    ? [...columns, adminColumn]
    : columns;

  const runOptions = runs.map((run) => ({
    value: run.id,
    label: `第 ${run.runNo} 次 · ${run.qualityStatus}`,
  }));
  const title = documentName ? `解析块：${documentName}` : "解析块";

  return (
    <Drawer
      title={title}
      open={open}
      onClose={onClose}
      width={860}
      destroyOnHidden
      extra={
        <Button
          icon={<ReloadOutlined />}
          onClick={() => void loadAll()}
          loading={loading}
        >
          刷新
        </Button>
      }
    >
      {noPublishedVersion ? (
        <Typography.Text type="secondary">该文档无已发布版本</Typography.Text>
      ) : (
        <Space direction="vertical" size="middle" style={{ width: "100%" }}>
          <Select
            placeholder="选择解析运行"
            value={selectedRunId ?? undefined}
            options={runOptions}
            onChange={(runId: number) => void handleRunChange(runId)}
            style={{ width: 240 }}
            disabled={runs.length === 0}
          />

          {runMeta ? (
            <Space wrap size="middle">
              <Tag color={RUN_STATUS_TAG[runMeta.qualityStatus]?.color}>
                {RUN_STATUS_TAG[runMeta.qualityStatus]?.label ?? runMeta.qualityStatus}
              </Tag>
              <Typography.Text type="secondary">
                解析器：{runMeta.parserName}
              </Typography.Text>
              <Typography.Text type="secondary">
                schema：{runMeta.schemaVersion}
              </Typography.Text>
              <Typography.Text type="secondary">
                块数：{runMeta.blockCount}
              </Typography.Text>
              <Typography.Text type="secondary">
                页数：{runMeta.pageCount ?? "—"}
              </Typography.Text>
            </Space>
          ) : null}

          <Table
            rowKey="blockId"
            size="small"
            loading={loading}
            dataSource={blocks}
            columns={allColumns}
            pagination={false}
            scroll={{ x: 820 }}
            locale={{ emptyText: "暂无解析块（该版本可能尚未解析完成）" }}
          />

          {nextCursor != null ? (
            <Button loading={loadingMore} onClick={() => void loadMore()}>
              加载更多
            </Button>
          ) : null}
        </Space>
      )}

      <Modal
        title="修正解析块"
        open={correcting !== null}
        onOk={() => void handleCorrectionSubmit()}
        onCancel={() => setCorrecting(null)}
        okText="提交修正"
        cancelText="取消"
        confirmLoading={submitting}
        destroyOnHidden
      >
        <Input.TextArea
          rows={4}
          value={correctionText}
          placeholder="请输入修正后的文本"
          onChange={(event) => setCorrectionText(event.target.value)}
        />
        {correcting ? (
          <div style={{ marginTop: 8, color: "#888", fontSize: 12 }}>
            块号 {correcting.blockNo} · 当前修订 {correcting.revision}
          </div>
        ) : null}
      </Modal>
    </Drawer>
  );
}
