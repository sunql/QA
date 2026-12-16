/** 对象工作台落地页（ONT-02 补充）。
 *
 * **为什么有这一页**：对象工作台本体是「业务对象详情页」的新形态
 * （`/business-objects/:code`），原先只能从业务对象目录点进去 ⇒ 入口太深。
 * 这一页给出**独立入口**：列出对象 → 点「进入工作台」跳到该对象的工作台详情。
 *
 * 数据源复用既有 `GET /api/v1/business-objects`（不新建后端接口）。
 */

import { useEffect, useMemo, useState } from "react";
import { Alert, Button, Card, Empty, Input, Space, Spin, Tag } from "antd";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router-dom";
import { listBusinessObjects } from "../../api/businessObject";
import type { BusinessObject } from "../../types/businessObject";
import ObjectModelingWizard from "./ObjectModelingWizard";
import { useAuthStore } from "../../stores/authStore";

export default function ObjectWorkbenchListPage(): JSX.Element {
  const { t } = useTranslation();
  const [rows, setRows] = useState<BusinessObject[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [keyword, setKeyword] = useState("");
  const [wizardOpen, setWizardOpen] = useState(false);
  const navigate = useNavigate();
  // D02：身份变化 ⇒ 清空旧列表并重拉；cancel 标志丢弃迟到旧响应。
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
      <h2 style={{ marginBottom: 16 }}>{t("objectWorkbench.list.title")}</h2>
      <Space style={{ marginBottom: 12 }} wrap>
        {/* 从零开始的入口：建模向导自己会建类 + 属性 + 业务对象。
            此前向导只在「已有对象的工作台页」里可开 ⇒ 没有对象就打不开向导 ⇒
            「新建 → 拿到工作台数据」这条路走不通（2026-12-15 本地反馈）。 */}
        <Button type="primary" onClick={() => setWizardOpen(true)}>
          {t("objectWorkbench.list.newModeling")}
        </Button>
        <Input
          allowClear
          style={{ width: 260 }}
          placeholder={t("objectWorkbench.list.searchPlaceholder")}
          value={keyword}
          onChange={(event) => setKeyword(event.target.value)}
        />
        <span>{t("objectWorkbench.list.total", { count: filtered.length })}</span>
      </Space>

      {error ? (
        <Alert
          type="error"
          showIcon
          message={t("objectWorkbench.list.loadFailed", { detail: error })}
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
              extra={<Tag>{row.code}</Tag>}
            >
              <Space direction="vertical" size={4} style={{ width: "100%" }}>
                <Space size={4} wrap>
                  <Tag color="blue">{row.primaryDomainId}</Tag>
                  {row.headerClassId == null ? (
                    <Tag color="warning">{t("objectWorkbench.unbound")}</Tag>
                  ) : null}
                  {row.graphLabel ? <Tag>{row.graphLabel}</Tag> : null}
                </Space>
                <Link to={`/business-objects/${encodeURIComponent(row.code)}`}>
                  {t("objectWorkbench.list.enter")}
                </Link>
              </Space>
            </Card>
          ))}
        </div>
      )}

      <ObjectModelingWizard
        open={wizardOpen}
        onClose={() => setWizardOpen(false)}
        onCreated={(created) => {
          setWizardOpen(false);
          navigate(`/business-objects/${encodeURIComponent(created)}`);
        }}
      />
    </div>
  );
}
