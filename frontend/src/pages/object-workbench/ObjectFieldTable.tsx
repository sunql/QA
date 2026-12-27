/** 对象定义的「所属类 + 业务名（字段）」两块表（ONT-02）。
 *
 * 抽成独立组件：工作台页面文件已接近行数红线，且这两块表自带一套交互
 * （① 所属类行点选 ⇒ 字段表按类过滤；② 字段表搜索 + 行内编辑）。
 *
 * ⚠️ 面向非本体专家（《界面可用性与可理解性规范》2.3）：
 * 每一列都有「这一列是什么」的提示；契约标识符（技术标识 / 来源表）**保留原键**
 * 并旁注中文解释。
 */

import { Button, Input, Space, Table, Tag, Tooltip } from "antd";
import { useTranslation } from "react-i18next";
import type { WorkbenchField, WorkbenchClass } from "../../types/objectWorkbench";
import { enumLabel } from "./objectWorkbenchLabels";
import { columnTitle } from "./objectWorkbenchUi";

export interface ObjectFieldTableProps {
  /** 对象作用域内的类（所属类表数据源） */
  classes: WorkbenchClass[];
  /** 字段（业务名表数据源） */
  fields: WorkbenchField[];
  /** 当前选中的类 id（null ⇒ 显示全部） */
  selectedClassId: number | null;
  onSelectClass: (classId: number) => void;
  /** 字段搜索关键词 */
  keyword: string;
  onKeywordChange: (value: string) => void;
  /** 打开字段维护抽屉（第二参 = 触发元素，抽屉关闭后焦点回到它） */
  onEditField: (field: WorkbenchField, trigger: HTMLElement | null) => void;
  /** 打开本体类管理抽屉 */
  onManageClasses: () => void;
  /** 该字段所属类名（用于过滤提示） */
  classNameOf: (classId: number) => string | null;
}

export default function ObjectFieldTable({
  classes,
  fields,
  selectedClassId,
  onSelectClass,
  keyword,
  onKeywordChange,
  onEditField,
  onManageClasses,
  classNameOf,
}: ObjectFieldTableProps): JSX.Element {
  const { t } = useTranslation();

  const visibleFields = fields.filter((field) => {
    if (selectedClassId != null && field.classId !== selectedClassId) {
      return false;
    }
    const needle = keyword.trim().toLowerCase();
    if (!needle) return true;
    return (
      (field.businessName ?? "").toLowerCase().includes(needle) ||
      field.technicalName.toLowerCase().includes(needle) ||
      (field.source ?? "").toLowerCase().includes(needle) ||
      field.className.toLowerCase().includes(needle)
    );
  });

  return (
    <Space direction="vertical" style={{ width: "100%" }} size={12}>
      <Table
        size="small"
        rowKey="id"
        pagination={false}
        // 横向滚动兜底：窄内容区里宁可横向滚动，也不压扁列宽（否则中文被逐字竖排）
        scroll={{ x: "max-content" }}
        // ① 行可点选：选中该类 ⇒ 下方字段表只显示该类；再点一次 ⇒ 恢复全部
        onRow={(row) => ({
          onClick: () => onSelectClass(row.id),
          style: {
            cursor: "pointer",
            background:
              selectedClassId === row.id
                ? "var(--ant-color-primary-bg, #e6f4ff)"
                : undefined,
          },
        })}
        dataSource={classes}
        columns={[
          {
            title: columnTitle(
              t("objectWorkbench.field.className"),
              t("objectWorkbench.colHint.className"),
            ),
            dataIndex: "className",
          },
          {
            title: columnTitle(
              t("objectWorkbench.field.role"),
              t("objectWorkbench.colHint.role"),
            ),
            dataIndex: "role",
            render: (role: string) => (
              <Tag color={role === "HEADER" ? "blue" : "default"}>
                {enumLabel(t, "classRole", role)}
              </Tag>
            ),
          },
          {
            title: columnTitle(
              t("objectWorkbench.field.source"),
              t("objectWorkbench.colHint.classSource"),
            ),
            dataIndex: "sourceTable",
            render: (value: string | null) =>
              value ? (
                <Tooltip title={t("objectWorkbench.idKind.sourceTable")}>
                  <span>{value}</span>
                </Tooltip>
              ) : (
                t("common.dash")
              ),
          },
          {
            title: columnTitle(
              t("objectWorkbench.field.owner"),
              t("objectWorkbench.colHint.classOwner"),
            ),
            dataIndex: "objectOwner",
            render: (value: string | null) => value ?? t("common.dash"),
          },
          {
            title: columnTitle(
              t("objectWorkbench.field.shared"),
              t("objectWorkbench.colHint.classShared"),
            ),
            dataIndex: "shared",
            render: (shared: boolean, row) =>
              shared ? (
                <Tag color="orange">
                  {t("objectWorkbench.field.sharedTag")}（
                  {row.impactObjectCodes.join("、")}）
                </Tag>
              ) : (
                t("common.dash")
              ),
          },
        ]}
      />
      <Tooltip title={t("objectWorkbench.actionHint.manageClass")}>
        <Button onClick={onManageClasses}>
          {t("objectWorkbench.manage.openClass")}
        </Button>
      </Tooltip>
      {/* ② 搜索框（原右侧栏搬来）+ 当前过滤态提示 */}
      <Space wrap>
        <Input
          allowClear
          style={{ width: 260 }}
          placeholder={t("objectWorkbench.sidebar.searchPlaceholder")}
          value={keyword}
          onChange={(event) => onKeywordChange(event.target.value)}
          aria-label={t("objectWorkbench.sidebar.searchLabel")}
        />
        {selectedClassId != null ? (
          <Tag color="blue" closable onClose={() => onSelectClass(selectedClassId)}>
            {t("objectWorkbench.field.filteredByClass", {
              className:
                classNameOf(selectedClassId) ??
                t("objectWorkbench.field.unknownClass"),
            })}
          </Tag>
        ) : null}
      </Space>
      <Table
        size="small"
        rowKey="id"
        scroll={{ x: "max-content" }}
        dataSource={visibleFields}
        columns={[
          {
            title: columnTitle(
              t("objectWorkbench.field.businessName"),
              t("objectWorkbench.colHint.fieldBusinessName"),
            ),
            dataIndex: "businessName",
            render: (value: string | null, row: WorkbenchField) => (
              <button
                type="button"
                onClick={(event) => onEditField(row, event.currentTarget)}
                aria-label={t("objectWorkbench.field.openLabel", {
                  name: row.businessName ?? row.technicalName,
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
                {value ?? row.technicalName}
              </button>
            ),
          },
          {
            title: columnTitle(
              t("objectWorkbench.field.technicalName"),
              t("objectWorkbench.colHint.fieldTechnicalName"),
            ),
            dataIndex: "technicalName",
          },
          {
            title: columnTitle(
              t("objectWorkbench.field.className"),
              t("objectWorkbench.colHint.fieldClass"),
            ),
            dataIndex: "className",
          },
          {
            title: columnTitle(
              t("objectWorkbench.field.unit"),
              t("objectWorkbench.colHint.fieldUnit"),
            ),
            dataIndex: "unit",
            render: (value: string | null) => value ?? t("common.dash"),
          },
          {
            title: columnTitle(
              t("objectWorkbench.field.allowedValues"),
              t("objectWorkbench.colHint.fieldAllowedValues"),
            ),
            dataIndex: "allowedValues",
            render: (value: string[] | null) =>
              value && value.length > 0 ? value.join("、") : t("common.dash"),
          },
          {
            title: columnTitle(
              t("objectWorkbench.field.source"),
              t("objectWorkbench.colHint.fieldSource"),
            ),
            dataIndex: "source",
            render: (value: string | null) =>
              value ? (
                <Tooltip title={t("objectWorkbench.idKind.sourceTable")}>
                  <span>{value}</span>
                </Tooltip>
              ) : (
                t("common.dash")
              ),
          },
          {
            title: columnTitle(
              t("objectWorkbench.field.nullable"),
              t("objectWorkbench.colHint.fieldNullable"),
            ),
            dataIndex: "isNullable",
            render: (value: boolean) =>
              value ? t("objectWorkbench.field.yes") : t("objectWorkbench.field.no"),
          },
          {
            title: columnTitle(
              t("objectWorkbench.field.shared"),
              t("objectWorkbench.colHint.fieldShared"),
            ),
            dataIndex: "impactObjectCodes",
            render: (codes: string[]) =>
              codes.length > 0 ? (
                <Tag color="orange">{t("objectWorkbench.field.sharedTag")}</Tag>
              ) : (
                t("common.dash")
              ),
          },
          {
            title: columnTitle(
              t("objectWorkbench.field.action"),
              t("objectWorkbench.colHint.fieldAction"),
            ),
            key: "action",
            render: (_: unknown, row: WorkbenchField) => (
              <Tooltip title={t("objectWorkbench.actionHint.fieldEdit")}>
                <Button
                  size="small"
                  onClick={(event) => onEditField(row, event.currentTarget)}
                >
                  {t("common.edit")}
                </Button>
              </Tooltip>
            ),
          },
        ]}
      />
    </Space>
  );
}
