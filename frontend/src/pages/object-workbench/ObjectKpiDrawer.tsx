/** 业务指标抽屉（ONT-02 业务能力区）—— **KPI 目录口径**。
 *
 * 两个抽屉：
 * 1. **详情**（只读）——点业务指标行打开：业务指标编码/名称/业务定义/公式/分子/分母/
 *    粒度/单位/数据来源/责任部门/状态/版本/更新时间（**KPI 目录的完整字段**）。
 * 2. **新增业务指标**——复用 KPI 目录的创建能力（``POST /api/v1/kpi-catalog``），
 *    字段与 KPI 目录「新建业务指标」窗口一致（业务指标编码/名称/业务定义/公式/分子/分母/
 *    粒度/单位/数据来源/责任部门/状态）。
 *
 * **口径说明**：业务指标的 SSOT 是 ``kpi_catalog``；``ontology_metric`` 只是本体侧镜像，
 * 工作台业务能力区**不再**以它为数据源。
 */

import { useEffect, useState } from "react";
import { Alert, Descriptions, Drawer, Tooltip } from "antd";
import { useTranslation } from "react-i18next";
import { getKpi } from "../../api/kpiCatalog";
import KpiCatalogFormModal from "../../components/kpi/KpiCatalogFormModal";
import type { KpiCatalog } from "../../types/kpiCatalog";
import { enumLabel } from "./objectWorkbenchLabels";


export interface ObjectKpiDetailDrawerProps {
  kpiId: number | null;
  onClose: () => void;
}

export function ObjectKpiDetailDrawer({
  kpiId,
  onClose,
}: ObjectKpiDetailDrawerProps): JSX.Element {
  const { t } = useTranslation();
  const [kpi, setKpi] = useState<KpiCatalog | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (kpiId == null) {
      setKpi(null);
      setError(null);
      return;
    }
    let cancelled = false;
    setKpi(null);
    setError(null);
    void getKpi(kpiId)
      .then((row) => {
        if (!cancelled) setKpi(row);
      })
      .catch((cause: unknown) => {
        if (!cancelled) {
          setError(cause instanceof Error ? cause.message : String(cause));
        }
      });
    return () => {
      cancelled = true;
    };
  }, [kpiId]);

  const row = (key: string, label: string, value: React.ReactNode) => ({
    key,
    label,
    children: value,
  });

  return (
    <Drawer
      open={kpiId != null}
      width={680}
      title={t("objectWorkbench.kpi.detailTitle")}
      onClose={onClose}
    >
      {error ? (
        <Alert
          type="error"
          showIcon
          message={t("objectWorkbench.kpi.loadFailed", { detail: error })}
        />
      ) : null}
      {kpi ? (
        <Descriptions
          size="small"
          column={1}
          items={[
            row("code", t("objectWorkbench.kpi.code"), kpi.kpiCode),
            row("name", t("objectWorkbench.kpi.name"), kpi.kpiName),
            row(
              "definition",
              t("objectWorkbench.kpi.definition"),
              kpi.businessDefinition ?? t("common.dash"),
            ),
            row("formula", t("objectWorkbench.kpi.formula"), kpi.formula ?? t("common.dash")),
            row("numerator", t("objectWorkbench.kpi.numerator"), kpi.numerator ?? t("common.dash")),
            row(
              "denominator",
              t("objectWorkbench.kpi.denominator"),
              kpi.denominator ?? t("common.dash"),
            ),
            row("grain", t("objectWorkbench.kpi.grain"), kpi.grain ?? t("common.dash")),
            row("unit", t("objectWorkbench.kpi.unit"), kpi.unit ?? t("common.dash")),
            row(
              "dataSource",
              t("objectWorkbench.kpi.dataSource"),
              kpi.dataSource ?? t("common.dash"),
            ),
            row(
              "datasource",
              t("objectWorkbench.kpi.datasource"),
              kpi.datasourceId != null ? (
                <Tooltip title={t("objectWorkbench.kpi.datasourceHint")}>
                  <span>{String(kpi.datasourceId)}</span>
                </Tooltip>
              ) : (
                t("common.dash")
              ),
            ),
            row("owner", t("objectWorkbench.kpi.owner"), kpi.owner ?? t("common.dash")),
            row(
              "status",
              t("objectWorkbench.kpi.status"),
              enumLabel(t, "kpiStatus", kpi.status),
            ),
            row("version", t("objectWorkbench.kpi.version"), kpi.version),
            row(
              "updated",
              t("objectWorkbench.kpi.updated"),
              kpi.updatedTime ?? t("common.dash"),
            ),
          ]}
        />
      ) : null}
    </Drawer>
  );
}

export interface ObjectKpiCreateDrawerProps {
  open: boolean;
  onClose: () => void;
  onCreated: () => void;
}

/** 「新建业务指标」—— **复用 KPI 目录的同一个窗口组件**（字段集/校验/提交口径完全一致）。
 *
 * 此前工作台侧是手写的子集表单 ⇒ 两边不一致（2026-12-15 本地反馈）。
 */
export function ObjectKpiCreateDrawer({
  open,
  onClose,
  onCreated,
}: ObjectKpiCreateDrawerProps): JSX.Element {
  return (
    <KpiCatalogFormModal
      open={open}
      record={null}
      onCancel={onClose}
      onSaved={onCreated}
    />
  );
}
