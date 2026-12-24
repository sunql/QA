/** 明细下钻 / 收藏 / 分析报告面板（CHAT-02 · V1.5.1 A 线）。
 *
 * 规则（与回答卡片同源的铁律）：
 * - **只呈现**：行、合计、单位、版本、缺口全部来自服务端
 *   （`/api/v1/chat-analysis`）；前端不重算、不由当前页行数推总量；
 * - **状态分离**：加载中 / 空结果 / 口径不可用 / 失权（403）各有各的呈现，
 *   「查不到」≠「查不动」；
 * - **筛选保留**：下钻回显服务端的 `filters`（原筛选不被前端悄悄丢掉）；
 * - **收藏只存定义**：前端不缓存任何结果，重开由服务端按当前权限重查。
 */

import { useCallback, useMemo, useState } from "react";
import { Alert, Button, Space, Table, Typography, message } from "antd";
import { useTranslation } from "../../../i18n";
import {
  EMPTY_CHAT_FILTER,
  createChatExport,
  createChatFavorite,
  downloadChatExport,
  drilldownChat,
} from "../../../api/chatAnalysis";
import type {
  ChatDrilldownRead,
  ChatExportRead,
  ChatFavoriteRead,
  ChatFilterDefinition,
} from "../../../api/chatAnalysis";
import { downloadBlob } from "../../../utils/download";

const { Text } = Typography;

/** 下钻目标（业务对象 + 指标键 + 执行号）。 */
export interface ChatDrilldownTarget {
  /** 业务对象码；可省略（服务端由指标键反查）。 */
  objectCode?: string | null;
  metricCode?: string | null;
  question?: string | null;
  executionId?: string | null;
  /** 初始筛选（通常来自回答卡片的范围）。 */
  filters?: ChatFilterDefinition;
}

export interface AnswerDrilldownPanelProps {
  target: ChatDrilldownTarget;
}

type PanelState = "idle" | "loading" | "ready" | "error";

function describeFilters(filters: ChatFilterDefinition | null): string {
  if (!filters) return "-";
  const parts: string[] = [];
  if (filters.orgCodes.length > 0) parts.push(filters.orgCodes.join(","));
  if (filters.supplierKeys.length > 0) parts.push(filters.supplierKeys.join(","));
  if (filters.overdueOnly) parts.push("overdue");
  return parts.length > 0 ? parts.join(" / ") : "-";
}

function errorMessageOf(error: unknown): { kind: "forbidden" | "unavailable"; text: string } {
  const status = (error as { response?: { status?: number } })?.response?.status;
  if (status === 403) return { kind: "forbidden", text: "forbidden" };
  return { kind: "unavailable", text: "unavailable" };
}

export function AnswerDrilldownPanel({ target }: AnswerDrilldownPanelProps) {
  const { t } = useTranslation();
  const [state, setState] = useState<PanelState>("idle");
  const [result, setResult] = useState<ChatDrilldownRead | null>(null);
  const [errorKind, setErrorKind] = useState<"forbidden" | "unavailable" | null>(null);
  const [favorites, setFavorites] = useState<ChatFavoriteRead[]>([]);
  const [busy, setBusy] = useState(false);

  const filters = useMemo<ChatFilterDefinition>(
    () => target.filters ?? EMPTY_CHAT_FILTER,
    [target.filters],
  );

  const runDrilldown = useCallback(async () => {
    setState("loading");
    setErrorKind(null);
    try {
      const read = await drilldownChat({
        objectCode: target.objectCode,
        metricCode: target.metricCode ?? null,
        question: target.question ?? null,
        executionId: target.executionId ?? null,
        filters,
        offset: 0,
        limit: 20,
      });
      setResult(read);
      setState("ready");
    } catch (error) {
      const info = errorMessageOf(error);
      setErrorKind(info.kind);
      setState("error");
    }
  }, [filters, target]);

  const saveFavorite = useCallback(async () => {
    setBusy(true);
    try {
      const created = await createChatFavorite({
        title: target.question?.slice(0, 60) || target.objectCode || "chat-analysis",
        question: target.question || target.objectCode || "chat-analysis",
        objectCode: target.objectCode ?? null,
        metricCode: target.metricCode ?? null,
        filters,
      });
      setFavorites((current) => [created, ...current]);
      message.success(t("chatAnalysis.favoriteSaved"));
    } catch {
      message.error(t("chatAnalysis.favoriteFailed"));
    } finally {
      setBusy(false);
    }
  }, [filters, t, target]);

  const exportArtifact = useCallback(
    async (format: "excel" | "report") => {
      setBusy(true);
      try {
        const created: ChatExportRead = await createChatExport({
          title: target.question?.slice(0, 60) || target.objectCode || "chat-analysis",
          question: target.question || target.objectCode || "chat-analysis",
          objectCode: target.objectCode ?? null,
          metricCode: target.metricCode ?? null,
          filters,
          format,
        });
        const blob = await downloadChatExport(created.id);
        downloadBlob(
          blob,
          format === "excel" ? "chat-analysis-detail.xlsx" : "chat-analysis-report.md",
        );
      } catch {
        message.error(t("chatAnalysis.exportFailed"));
      } finally {
        setBusy(false);
      }
    },
    [filters, t, target],
  );

  const columns = useMemo(() => {
    const first = result?.rows[0];
    if (!first) return [];
    return Object.keys(first)
      .filter((key) => key !== "key")
      .map((key) => ({ title: key, dataIndex: key, key }));
  }, [result]);

  return (
    <div data-testid="chat-analysis-panel">
      <Space wrap>
        <Button size="small" onClick={runDrilldown} loading={state === "loading"}>
          {t("chatAnalysis.drilldown")}
        </Button>
        <Button size="small" onClick={saveFavorite} loading={busy}>
          {t("chatAnalysis.favorite")}
        </Button>
        <Button size="small" onClick={() => exportArtifact("excel")} loading={busy}>
          {t("chatAnalysis.exportExcel")}
        </Button>
        <Button size="small" onClick={() => exportArtifact("report")} loading={busy}>
          {t("chatAnalysis.exportReport")}
        </Button>
      </Space>

      {state === "error" ? (
        <Alert
          style={{ marginTop: 8 }}
          type="error"
          showIcon
          data-testid="chat-analysis-error"
          message={
            errorKind === "forbidden"
              ? t("chatAnalysis.forbidden")
              : t("chatAnalysis.unavailable")
          }
        />
      ) : null}

      {state === "ready" && result ? (
        <div data-testid="chat-analysis-result">
          {result.state === "UNAVAILABLE" ? (
            <Alert
              style={{ marginTop: 8 }}
              type="warning"
              showIcon
              data-testid="chat-analysis-unavailable"
              message={t("chatAnalysis.unavailable")}
              description={result.detail ?? result.reason ?? undefined}
            />
          ) : (
            <>
              <Text type="secondary" style={{ fontSize: 12 }} data-testid="chat-analysis-total">
                {t("chatAnalysis.total", { total: result.total ?? 0 })}
                {result.unit ? ` · ${result.unit}` : ""}
              </Text>
              <Text
                type="secondary"
                style={{ fontSize: 12, display: "block" }}
                data-testid="chat-analysis-filters"
              >
                {t("chatAnalysis.filters")}：{describeFilters(result.filters)}
              </Text>
              <Text
                type="secondary"
                style={{ fontSize: 12, display: "block" }}
                data-testid="chat-analysis-version"
              >
                {t("chatAnalysis.version")}：{result.semanticVersion ?? "unknown"}
              </Text>
              {result.mixedUnits ? (
                <Alert
                  style={{ marginTop: 8 }}
                  type="warning"
                  showIcon
                  data-testid="chat-analysis-mixed-units"
                  message={t("chatAnalysis.mixedUnits")}
                />
              ) : null}
              {result.warnings.map((warning) => (
                <Alert
                  key={warning}
                  style={{ marginTop: 8 }}
                  type="info"
                  data-testid="chat-analysis-warning"
                  message={warning}
                />
              ))}
              <Table
                size="small"
                style={{ marginTop: 8 }}
                rowKey={(row) => String(row.rowKey ?? row.poNo ?? "")}
                columns={columns}
                dataSource={result.rows.map(
                  (row, index) => ({ ...row, key: index }) as Record<string, unknown>,
                )}
                pagination={false}
                scroll={{ x: 720 }}
              />
            </>
          )}
        </div>
      ) : null}

      {favorites.length > 0 ? (
        <div data-testid="chat-analysis-favorites" style={{ marginTop: 8 }}>
          <Text type="secondary" style={{ fontSize: 12 }}>
            {t("chatAnalysis.favoriteList")}
          </Text>
          <ul>
            {favorites.map((favorite) => (
              <li key={favorite.id}>{favorite.title}</li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

export default AnswerDrilldownPanel;
