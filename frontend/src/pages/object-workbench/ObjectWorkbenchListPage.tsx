/** 对象工作台落地页（ONT-02 补充）。
 *
 * **为什么有这一页**：对象工作台本体是「业务对象详情页」的新形态
 * （`/business-objects/:code`），原先只能从业务对象目录点进去 ⇒ 入口太深。
 * 这一页给出**独立入口**：列出对象 → 点「进入工作台」跳到该对象的工作台详情。
 *
 * 数据源复用既有 `GET /api/v1/business-objects`（不新建后端接口）。
 *
 * ⚠️ 面向非本体专家（《界面可用性与可理解性规范》）：
 * - 顶部说明「这页干什么 / 副作用边界」；
 * - 卡片上的**契约标识符**（对象代码 / 主数据域 / 图谱标签）保留原键 + 旁注中文解释；
 * - 每个动作按钮有一句话说明。
 */

import { useEffect, useMemo, useState } from "react";
import { Alert, Button, Card, Empty, Input, Space, Spin, Tag, Tooltip } from "antd";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router-dom";
import { listBusinessObjects } from "../../api/businessObject";
import type { BusinessObject } from "../../types/businessObject";
import ObjectModelingWizard from "./ObjectModelingWizard";
import { useAuthStore } from "../../stores/authStore";
import { useDataPerspective } from "../data-perspective/DataPerspectiveContext";
import PerspectiveSwitcher from "../data-perspective/PerspectiveSwitcher";
import HelpDrawer from "../../components/common/HelpDrawer";
import { appendPerspective } from "../data-perspective/dataPerspective";

export default function ObjectWorkbenchListPage(): JSX.Element {
  const { t } = useTranslation();
  const { perspective } = useDataPerspective();
  const detailHref = (code: string): string =>
    appendPerspective(`/business-objects/${encodeURIComponent(code)}`, perspective);
  const [rows, setRows] = useState<BusinessObject[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [keyword, setKeyword] = useState("");
  const [wizardOpen, setWizardOpen] = useState(false);
  const navigate = useNavigate();
  // D02：身份变化 ⇒ 清空旧列表并重拉；cancel 标志丢弃迟到旧响应。
  // 写面闸门（与 BusinessObjectPage 的 canMaintainObjects **同口径**：角色含 admin）。
  // 服务端建模接口（POST /ontology/classes|properties、POST /business-objects）本就是
  // admin-only ⇒ 只读身份看到的入口必然 403 ⇒ 不给必然失败的入口。
  // ⚠️ 隐藏按钮**不是**闸门 —— 服务端仍会 403（前端只是不给必然失败的入口）。
  const canMaintainObjects = (useAuthStore((state) => state.user?.roles) ?? []).includes(
    "admin",
  );
  const authToken = useAuthStore((state) => state.token);
  const authUserId = useAuthStore((state) => state.user?.id ?? null);
  const authUsername = useAuthStore((state) => state.user?.username ?? null);
  const identityKey = `${authToken ?? ""}:${authUserId ?? ""}:${authUsername ?? ""}`;

  useEffect(() => {
    let cancelled = false;
    setRows([]);
    const load = async () => {
      setLoading(true);
      setError(null);
      try {
        const data = await listBusinessObjects();
        if (!cancelled) setRows(data);
      } catch (cause) {
        if (cancelled) return;
        setError(cause instanceof Error ? cause.message : String(cause));
      } finally {
        if (!cancelled) setLoading(false);
      }
    };
    void load();
    return () => {
      cancelled = true;
    };
  }, [identityKey]);

  const filtered = useMemo(() => {
    const needle = keyword.trim().toLowerCase();
    if (!needle) return rows;
    return rows.filter(
      (row) =>
        row.code.toLowerCase().includes(needle) ||
        row.name.toLowerCase().includes(needle),
    );
  }, [keyword, rows]);

  return (
    <div style={{ padding: 24 }}>
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          gap: 12,
          flexWrap: "wrap",
          marginBottom: 8,
        }}
      >
        <h2 style={{ margin: 0 }}>{t("objectWorkbench.list.title")}</h2>
        <div
          style={{
            display: "flex",
            alignItems: "center",
            gap: 12,
            flexWrap: "wrap",
          }}
        >
          <PerspectiveSwitcher />
          <HelpDrawer
            title={t("ui02.help.title", {
              page: t("objectWorkbench.list.title"),
            })}
            triggerAriaLabel={t("ui02.help.triggerLabel", {
              page: t("objectWorkbench.list.title"),
            })}
            triggerTestId="ui02-workbench-list-help-trigger"
            drawerTestId="ui02-workbench-list-help-content"
          >
            <Space direction="vertical" size={4} style={{ width: "100%" }}>
              <strong>{t("objectWorkbench.listIntro.title")}</strong>
              <span>{t("objectWorkbench.listIntro.purpose")}</span>
            </Space>
          </HelpDrawer>
        </div>
      </div>
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 12 }}
        message={t("objectWorkbench.listIntro.sideEffect")}
      />
      <Space style={{ marginBottom: 12 }} wrap>
        {/* 从零开始的入口：建模向导自己会建类 + 属性 + 业务对象。
            此前向导只在「已有对象的工作台页」里可开 ⇒ 没有对象就打不开向导 ⇒
            「新建 → 拿到工作台数据」这条路走不通（2026-12-15 本地反馈）。 */}
        {canMaintainObjects ? (
          <Tooltip title={t("objectWorkbench.actionHint.listNewModeling")}>
            <Button type="primary" onClick={() => setWizardOpen(true)}>
              {t("objectWorkbench.list.newModeling")}
            </Button>
          </Tooltip>
        ) : null}
        <Input
          allowClear
          style={{ width: 260 }}
          placeholder={t("objectWorkbench.list.searchPlaceholder")}
          value={keyword}
          onChange={(event) => setKeyword(event.target.value)}
          aria-label={t("objectWorkbench.list.searchPlaceholder")}
        />
        <span>{t("objectWorkbench.list.total", { count: filtered.length })}</span>
      </Space>

      {error ? (
        <Alert
          type="error"
          showIcon
          message={t("objectWorkbench.list.loadFailed", { detail: error })}
          description={t("objectWorkbench.list.loadFailedHint")}
          style={{ marginBottom: 12 }}
        />
      ) : null}

      {loading ? (
        <Spin />
      ) : !error && filtered.length === 0 ? (
        <Empty description={t("objectWorkbench.list.empty")} />
      ) : (
        <div
          data-testid="ont02-workbench-list"
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fill, minmax(260px, 1fr))",
            gap: 12,
          }}
        >
          {filtered.map((row) => (
            <Card
              key={row.code}
              size="small"
              title={row.name}
              extra={
                <Tooltip title={t("objectWorkbench.listIntro.cardCode")}>
                  <Tag>
                    <span style={{ fontSize: 12, opacity: 0.65 }}>
                      {t("objectWorkbench.idKind.objectCode")}
                    </span>
                    {` ${row.code}`}
                  </Tag>
                </Tooltip>
              }
            >
              <Space direction="vertical" size={4} style={{ width: "100%" }}>
                <Space size={4} wrap>
                  <Tooltip title={t("objectWorkbench.listIntro.cardDomain")}>
                    <Tag color="blue">
                      <span style={{ fontSize: 12, opacity: 0.65 }}>
                        {t("objectWorkbench.idKind.domainCode")}
                      </span>
                      {` ${row.primaryDomainId}`}
                    </Tag>
                  </Tooltip>
                  {row.headerClassId == null ? (
                    <Tooltip title={t("objectWorkbench.listIntro.cardUnbound")}>
                      <Tag color="orange">{t("objectWorkbench.unbound")}</Tag>
                    </Tooltip>
                  ) : null}
                  {row.graphLabel ? (
                    <Tooltip title={t("objectWorkbench.listIntro.cardGraph")}>
                      <Tag>{row.graphLabel}</Tag>
                    </Tooltip>
                  ) : null}
                </Space>
                <Tooltip title={t("objectWorkbench.actionHint.listEnter")}>
                  <Link to={detailHref(row.code)}>
                    {t("objectWorkbench.list.enter")}
                  </Link>
                </Tooltip>
              </Space>
            </Card>
          ))}
        </div>
      )}

      {canMaintainObjects ? (
      <ObjectModelingWizard
        open={wizardOpen}
        onClose={() => setWizardOpen(false)}
        onCreated={(created) => {
          setWizardOpen(false);
          navigate(
            appendPerspective(
              `/business-objects/${encodeURIComponent(created)}`,
              perspective,
            ),
          );
        }}
      />
      ) : null}
    </div>
  );
}
