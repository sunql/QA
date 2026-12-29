/** 标准响应样本面板（CHAT-01 · V1.5.1 A 线）——「先用标准响应样本做展示」的落点。
 *
 * 这是**演练面板**：它把后端的标准响应样本（D1–D7 采购 / 生产双行）渲染成回答
 * 卡片，并提供**追问修改范围 / 重置 / 切维度 / 排序 / 翻页**的真实往返
 * ——每个动作都重新向服务端取数，前端不做本地过滤、不做本地排序。
 *
 * ⚠️ 开关 `ENABLE_ANSWER_SAMPLES` 默认**关** ⇒ 未开启时本面板**不渲染**
 * （`capabilities.enabled === false` ⇒ 直接返回 null），生产环境看不到它。
 *
 * 真值锚点（总控 §9.1）：A 共 2 行 60 件；追问甲 1 行 30 件；A+B 3 行 140 件；
 * 生产同期间两行计划 100/50、完成 80/30 ⇒ 110/150 = 73.33%。
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import { Button, Card, Drawer, Segmented, Space, Typography } from "antd";
import { useTranslation } from "../../../i18n";
import {
  getAnswerSampleCapabilities,
  getProcurementAnswerSample,
  getProductionAnswerSample,
  type ProcurementAnswerSampleQuery,
} from "../../../api/answerSamples";
import { useAuthStore } from "../../../stores/authStore";
import { AnswerCard } from "./AnswerCard";
import { AnswerStatusBanner } from "./AnswerStatusBanner";
import type { AnswerCardModel } from "../../../types/answerCard";

const { Text } = Typography;

type Dataset = "procurement" | "production";
type GroupBy = "none" | "supplier" | "promiseDate";
type ScopePreset = "initial" | "expanded";

/**
 * 样本数据集使用的合成组织键（D1–D7 真值锚点：A / B）。
 * ⚠️ 服务端授权口径（V1.5.2 CHAT-01）会按 DB 身份派生授权组织并与 `orgs` 求交：
 * 请求授权外组织 ⇒ 403。前端只允许在本人授权组织内构造 `orgs`：
 * - 初始范围（重置基准）：本人已授权的首个样本组织（有 A 时为 A），未限定供应商；
 * - 没有任何样本组织授权 ⇒ 不传 `orgs`，交给服务端按本人全部授权组织派生（不越界）。
 */
const SAMPLE_ORGS = ["A", "B"] as const;

export interface AnswerSamplePanelProps {
  /** 样本是否可用（由上层探测后传入；缺省 = 自行探测）。 */
  enabled?: boolean;
}

export function AnswerSamplePanel({ enabled }: AnswerSamplePanelProps) {
  const { t } = useTranslation();
  const userOrgs = useAuthStore((state) => state.user?.organizations);
  const authorizedSampleOrgs = useMemo(
    () => SAMPLE_ORGS.filter((org) => userOrgs?.includes(org)),
    [userOrgs],
  );
  const [available, setAvailable] = useState<boolean | null>(enabled ?? null);
  const [dataset, setDataset] = useState<Dataset>("procurement");
  const [groupBy, setGroupBy] = useState<GroupBy>("supplier");
  const [scopePreset, setScopePreset] = useState<ScopePreset>("initial");
  const [suppliers, setSuppliers] = useState<string[]>([]);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(20);
  const [sortBy, setSortBy] = useState<string | undefined>(undefined);
  const [sortOrder, setSortOrder] = useState<"asc" | "desc" | undefined>(undefined);
  const [card, setCard] = useState<AnswerCardModel | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<{ kind: "forbidden" | "timeout"; detail: string } | null>(null);
  // ⚠️ **默认收起**：本面板是**演练面板**，常驻展开会挤掉对话区（对话窗口看不到）⇒
  // 改为「点击入口才在抽屉里展开」，不占用对话区空间。
  const [open, setOpen] = useState(false);
  // 请求范围（只在本人授权组织内构造；`forceRender` 下仅抽屉展开后才真正取数）。
  const orgs = useMemo<string[]>(
    () =>
      scopePreset === "expanded"
        ? [...authorizedSampleOrgs]
        : authorizedSampleOrgs.slice(0, 1),
    [scopePreset, authorizedSampleOrgs],
  );

  useEffect(() => {
    if (enabled !== undefined) {
      setAvailable(enabled);
      return;
    }
    let cancelled = false;
    void getAnswerSampleCapabilities()
      .then((caps) => {
        if (!cancelled) setAvailable(caps.enabled);
      })
      .catch(() => {
        if (!cancelled) setAvailable(false);
      });
    return () => {
      cancelled = true;
    };
  }, [enabled]);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      if (dataset === "production") {
        const next = await getProductionAnswerSample({});
        setCard(next);
      } else {
        const query: ProcurementAnswerSampleQuery = {
          orgs,
          suppliers,
          groupBy,
          offset: (page - 1) * pageSize,
          limit: pageSize,
        };
        if (sortBy) query.sortBy = sortBy;
        if (sortOrder) query.sortOrder = sortOrder;
        const next = await getProcurementAnswerSample(query);
        setCard(next);
      }
    } catch (err) {
      const status = (err as { status?: unknown } | null)?.status;
      setError({
        kind: status === 403 || status === 401 ? "forbidden" : "timeout",
        detail:
          status === 403 || status === 401
            ? t("answerCard.sample.forbidden")
            : t("answerCard.sample.failed"),
      });
      setCard(null);
    } finally {
      setLoading(false);
    }
  }, [dataset, groupBy, orgs, suppliers, page, pageSize, sortBy, sortOrder, t]);

  useEffect(() => {
    // 抽屉默认收起（forceRender 仍挂载内容）⇒ 只有展开时才请求样本，避免进入对话页
    // 就自动触发一次样本请求（越界时会在对话页弹 403 提示）。
    if (available !== true || !open) return;
    void load();
  }, [available, open, load]);

  if (available !== true) return null;

  const followUpSupplier = (): void => {
    setSuppliers(["甲"]);
    setPage(1);
  };

  const resetScope = (): void => {
    setScopePreset("initial");
    setSuppliers([]);
    setPage(1);
  };

  const expandScope = (): void => {
    setScopePreset("expanded");
    setSuppliers([]);
    setPage(1);
  };

  return (
    <>
      <Button
        size="small"
        data-testid="answer-sample-open"
        onClick={() => setOpen(true)}
        style={{ marginBottom: 12 }}
      >
        {t("answerCard.sample.title")}
      </Button>
      <Drawer
        open={open}
        onClose={() => setOpen(false)}
        width={720}
        title={t("answerCard.sample.title")}
        data-testid="answer-sample-drawer"
        // ⚠️ 内容常驻 DOM（forceRender）但**不可见** ⇒ ① 抽屉关闭时不占布局空间
        //    （常驻展开会挤掉对话区）；② 既有组件测试仍能按 testid 取到内容。
        forceRender
      >
      <Card
        size="small"
        data-testid="answer-sample-panel"
        title={t("answerCard.sample.title")}
      >
      <Space direction="vertical" size={8} style={{ width: "100%" }}>
        <Text type="secondary" style={{ fontSize: 12 }}>
          {t("answerCard.sample.notice")}
        </Text>
        <Space size={8} wrap>
          <Segmented
            size="small"
            value={dataset}
            data-testid="answer-sample-dataset"
            onChange={(value) => setDataset(value as Dataset)}
            options={[
              { label: t("answerCard.sample.procurement"), value: "procurement" },
              { label: t("answerCard.sample.production"), value: "production" },
            ]}
          />
          {dataset === "procurement" ? (
            <Segmented
              size="small"
              value={groupBy}
              data-testid="answer-sample-groupby"
              onChange={(value) => {
                setGroupBy(value as GroupBy);
                setPage(1);
              }}
              options={[
                { label: t("answerCard.sample.group.none"), value: "none" },
                { label: t("answerCard.sample.group.supplier"), value: "supplier" },
                { label: t("answerCard.sample.group.promiseDate"), value: "promiseDate" },
              ]}
            />
          ) : null}
        </Space>
        {dataset === "procurement" ? (
          <Space size={8} wrap>
            <Button size="small" data-testid="answer-sample-follow-up" onClick={followUpSupplier}>
              {t("answerCard.sample.followUpSupplier")}
            </Button>
            {authorizedSampleOrgs.length >= 2 ? (
              <Button size="small" data-testid="answer-sample-expand" onClick={expandScope}>
                {t("answerCard.sample.expandScope")}
              </Button>
            ) : null}
            <Button size="small" data-testid="answer-sample-reset" onClick={resetScope}>
              {t("answerCard.scope.reset")}
            </Button>
          </Space>
        ) : null}
        {loading ? <AnswerStatusBanner kind="loading" /> : null}
        {error ? <AnswerStatusBanner kind={error.kind} detail={error.detail} /> : null}
        {card ? (
          <AnswerCard
            card={card}
            onFollowUp={dataset === "procurement" ? followUpSupplier : undefined}
            onReset={dataset === "procurement" ? resetScope : undefined}
            onSortChange={(field, order) => {
              setSortBy(field);
              setSortOrder(order);
              setPage(1);
            }}
            onPageChange={(nextPage, nextSize) => {
              setPage(nextPage);
              setPageSize(nextSize);
            }}
          />
        ) : null}
      </Space>
    </Card>
      </Drawer>
    </>
  );
}

export default AnswerSamplePanel;
