/**
 * 对象工作台的**正文分区**（数据与知识 / 业务能力 / 权限治理 / 版本与运行）。
 *
 * 为什么要抽出来：
 * - `ObjectWorkbenchPage.tsx` 原本 826 行（已过 800 行红线）⇒ 新增说明必须抽文件；
 * - 这四个分区共用同一批「表格列说明 / 枚举中文化 / 动作说明」构件 ⇒ 抽出来更统一。
 *
 * ⚠️ 面向非本体专家：
 * - 每列都有「这一列是什么」的提示；
 * - 枚举（关系类型 / 对象类型）走 i18n，未知值回退显示原值；
 * - 每个动作按钮都有一句话说明（做什么 / 有没有不可逆后果 / 冲突怎么办）。
 */

import { App, Button, Descriptions, Space, Table, Tag, Tooltip } from "antd";
import type { TablePaginationConfig } from "antd";
import type { ObjectWorkbench, WorkbenchKpiOption } from "../../types/objectWorkbench";
import { enumLabel, type Translate } from "./objectWorkbenchLabels";
import { columnTitle } from "./objectWorkbenchUi";

export interface WorkbenchDataSectionProps {
  workbench: ObjectWorkbench;
  t: Translate;
  pagination: TablePaginationConfig;
  onOpenManage: (kind: "property" | "relation") => void;
}

/** 「数据与知识」分区：管理入口 + 语义关系清单。 */
export function WorkbenchDataSection({
  workbench,
  t,
  pagination,
  onOpenManage,
}: WorkbenchDataSectionProps): JSX.Element {
  return (
    <Space direction="vertical" style={{ width: "100%" }} size={12}>
      <Space wrap>
        <Tooltip title={t("objectWorkbench.actionHint.manageProperty")}>
          <Button onClick={() => onOpenManage("property")}>
            {t("objectWorkbench.manage.openProperty")}
          </Button>
        </Tooltip>
        <Tooltip title={t("objectWorkbench.actionHint.manageRelation")}>
          <Button onClick={() => onOpenManage("relation")}>
            {t("objectWorkbench.manage.openRelation")}
          </Button>
        </Tooltip>
      </Space>
      <Table
        size="small"
        rowKey="id"
        pagination={pagination}
        scroll={{ x: "max-content" }}
        dataSource={workbench.relations}
        columns={[
          {
            title: columnTitle(
              t("objectWorkbench.relation.source"),
              t("objectWorkbench.colHint.relationSource"),
            ),
            dataIndex: "sourceClassName",
            // 类名由**服务端**解析（另一侧常在对象作用域之外 ⇒ 前端自查查不到）
            render: (value: string | null, row) =>
              value ?? String(row.sourceClassId ?? t("common.dash")),
          },
          {
            title: columnTitle(
              t("objectWorkbench.relation.target"),
              t("objectWorkbench.colHint.relationTarget"),
            ),
            dataIndex: "targetClassName",
            render: (value: string | null, row) =>
              value ?? String(row.targetClassId ?? t("common.dash")),
          },
          {
            title: columnTitle(
              t("objectWorkbench.relation.type"),
              t("objectWorkbench.colHint.relationType"),
            ),
            dataIndex: "relationType",
            render: (value: string) => enumLabel(t, "relationType", value),
          },
          {
            title: columnTitle(
              t("objectWorkbench.relation.executable"),
              t("objectWorkbench.colHint.relationExecutable"),
            ),
            dataIndex: "hasExecutableJoin",
            render: (value: boolean) =>
              value ? (
                <Tag color="green">{t("objectWorkbench.relation.yes")}</Tag>
              ) : (
                <Tooltip title={t("objectWorkbench.relation.unverifiedHint")}>
                  <Tag color="orange">{t("objectWorkbench.relation.no")}</Tag>
                </Tooltip>
              ),
          },
        ]}
      />
    </Space>
  );
}

export interface WorkbenchCapabilitySectionProps {
  t: Translate;
  kpiOptions: WorkbenchKpiOption[];
  pagination: TablePaginationConfig;
  kpiBusy: boolean;
  onCreateKpi: () => void;
  onRefreshKpi: () => void;
  onOpenKpiDetail: (id: number) => void;
  onAttachKpi: (id: number) => void;
  onDetachKpi: (id: number) => void;
}

/** 「业务能力」分区：把已有业务指标挂到本对象上。 */
export function WorkbenchCapabilitySection({
  t,
  kpiOptions,
  pagination,
  kpiBusy,
  onCreateKpi,
  onRefreshKpi,
  onOpenKpiDetail,
  onAttachKpi,
  onDetachKpi,
}: WorkbenchCapabilitySectionProps): JSX.Element {
  return (
    <Space direction="vertical" style={{ width: "100%" }} size={12}>
      <Space wrap>
        <Tooltip title={t("objectWorkbench.actionHint.kpiCreate")}>
          <Button type="primary" onClick={onCreateKpi}>
            {t("objectWorkbench.kpi.createTitle")}
          </Button>
        </Tooltip>
        <Tooltip title={t("objectWorkbench.actionHint.kpiRefresh")}>
          <Button onClick={onRefreshKpi} loading={kpiBusy}>
            {t("objectWorkbench.kpi.refresh")}
          </Button>
        </Tooltip>
      </Space>
      <div style={{ fontSize: 12, opacity: 0.7 }}>
        {t("objectWorkbench.kpi.hint")}
      </div>
      <Table
        size="small"
        rowKey="id"
        pagination={pagination}
        scroll={{ x: "max-content" }}
        dataSource={kpiOptions}
        columns={[
          {
            title: columnTitle(
              t("objectWorkbench.kpi.name"),
              t("objectWorkbench.colHint.kpiName"),
            ),
            dataIndex: "kpiName",
            render: (value: string, row: WorkbenchKpiOption) => (
              <button
                type="button"
                onClick={() => onOpenKpiDetail(row.id)}
                aria-label={t("objectWorkbench.kpi.detailLabel", {
                  name: row.kpiName,
                })}
                style={{
                  background: "none",
                  border: "none",
                  padding: 0,
                  color: "inherit",
                  cursor: "pointer",
                  textAlign: "left",
                }}
              >
                {value}
                <span style={{ opacity: 0.65, marginInlineStart: 6 }}>
                  {row.kpiCode}
                </span>
              </button>
            ),
          },
          {
            title: columnTitle(
              t("objectWorkbench.kpi.definition"),
              t("objectWorkbench.colHint.kpiDefinition"),
            ),
            dataIndex: "businessDefinition",
            render: (value: string | null) => value ?? t("common.dash"),
          },
          {
            title: columnTitle(
              t("objectWorkbench.kpi.attached"),
              t("objectWorkbench.colHint.kpiAttached"),
            ),
            dataIndex: "attached",
            render: (value: boolean) =>
              value ? (
                <Tag color="green">{t("objectWorkbench.kpi.yes")}</Tag>
              ) : (
                <Tag>{t("objectWorkbench.kpi.no")}</Tag>
              ),
          },
          {
            title: columnTitle(
              t("objectWorkbench.kpi.action"),
              t("objectWorkbench.colHint.kpiAction"),
            ),
            key: "action",
            render: (_: unknown, row: WorkbenchKpiOption) =>
              row.attached ? (
                <Tooltip title={t("objectWorkbench.actionHint.kpiDetach")}>
                  <Button
                    size="small"
                    danger
                    disabled={kpiBusy}
                    onClick={() => onDetachKpi(row.id)}
                  >
                    {t("objectWorkbench.kpi.detach")}
                  </Button>
                </Tooltip>
              ) : (
                <Tooltip title={t("objectWorkbench.actionHint.kpiAttach")}>
                  <Button
                    size="small"
                    disabled={kpiBusy}
                    onClick={() => onAttachKpi(row.id)}
                  >
                    {t("objectWorkbench.kpi.attach")}
                  </Button>
                </Tooltip>
              ),
          },
        ]}
      />
    </Space>
  );
}

export interface WorkbenchGovernanceSectionProps {
  workbench: ObjectWorkbench;
  t: Translate;
}

/** 「权限治理」分区：服务端判定的能力位与受限原因（只读）。 */
export function WorkbenchGovernanceSection({
  workbench,
  t,
}: WorkbenchGovernanceSectionProps): JSX.Element {
  return (
    <Space direction="vertical" style={{ width: "100%" }} size={12}>
      <Descriptions
        size="small"
        column={1}
        items={[
          {
            key: "edit",
            label: t("objectWorkbench.governance.canEdit"),
            children: workbench.capabilities.canEditFields
              ? t("objectWorkbench.field.yes")
              : t("objectWorkbench.field.no"),
          },
          {
            key: "query",
            label: t("objectWorkbench.governance.canQuery"),
            children: workbench.capabilities.canQueryInstances
              ? t("objectWorkbench.field.yes")
              : t("objectWorkbench.field.no"),
          },
          {
            key: "publish",
            label: t("objectWorkbench.governance.canPublish"),
            children: workbench.capabilities.canPublish
              ? t("objectWorkbench.field.yes")
              : t("objectWorkbench.field.no"),
          },
          {
            key: "reasons",
            label: t("objectWorkbench.governance.reasons"),
            children:
              workbench.capabilities.reasons.length > 0
                ? workbench.capabilities.reasons.join("；")
                : t("common.dash"),
          },
        ]}
      />
      <Space wrap>
        <Tooltip title={t("objectWorkbench.actionHint.openOntology")}>
          <Button href="/ontology" target="_blank" rel="noreferrer">
            {t("objectWorkbench.governance.openOntology")}
          </Button>
        </Tooltip>
        <Tooltip title={t("objectWorkbench.actionHint.openPropertyAdmin")}>
          <Button href="/ontology-properties" target="_blank" rel="noreferrer">
            {t("objectWorkbench.governance.openPropertyAdmin")}
          </Button>
        </Tooltip>
      </Space>
    </Space>
  );
}

export interface WorkbenchVersionSectionProps {
  workbench: ObjectWorkbench;
  t: Translate;
}

/**
 * 「版本与运行」分区（只读）。
 *
 * ⚠️ 「查询实例 / 发布」两个按钮在本页**不执行**实际动作（真正的入口在
 * 「语义发布」页与实例查询入口）⇒ 点击时给出中文说明，而不是让用户点了没反应。
 */
export function WorkbenchVersionSection({
  workbench,
  t,
}: WorkbenchVersionSectionProps): JSX.Element {
  const { message } = App.useApp();
  const headerClass = workbench.classes.find((item) => item.role === "HEADER");
  const reasons = workbench.capabilities.reasons.join("；");
  return (
    <Space direction="vertical" style={{ width: "100%" }} size={12}>
      <Descriptions
        size="small"
        column={1}
        items={[
          {
            key: "revision",
            label: t("objectWorkbench.version.revision"),
            children: workbench.revision,
          },
          {
            key: "updated",
            label: t("objectWorkbench.version.updatedTime"),
            children: workbench.updatedTime ?? t("common.dash"),
          },
          {
            key: "classVersion",
            label: t("objectWorkbench.version.classVersion"),
            children: headerClass ? String(headerClass.version) : t("common.dash"),
          },
        ]}
      />
      <Space wrap>
        <Tooltip
          title={
            workbench.capabilities.canQueryInstances
              ? t("objectWorkbench.version.queryHint")
              : reasons
          }
        >
          <span>
            <Button
              disabled={!workbench.capabilities.canQueryInstances}
              onClick={() =>
                void message.info(t("objectWorkbench.version.queryHint"))
              }
            >
              {t("objectWorkbench.version.queryInstances")}
            </Button>
          </span>
        </Tooltip>
        <Tooltip
          title={
            workbench.capabilities.canPublish
              ? t("objectWorkbench.version.publishHint")
              : reasons
          }
        >
          <span>
            <Button
              disabled={!workbench.capabilities.canPublish}
              onClick={() =>
                void message.info(t("objectWorkbench.version.publishHint"))
              }
            >
              {t("objectWorkbench.version.publish")}
            </Button>
          </span>
        </Tooltip>
      </Space>
    </Space>
  );
}
