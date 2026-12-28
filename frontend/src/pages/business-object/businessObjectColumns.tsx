/** 业务对象列表的**列定义**（每列带「这一列是什么」的说明 + 标识符旁注中文）。
 *
 * 拆成独立文件的理由：列定义带**渲染逻辑**（数据域中文化 / 标识符旁注 /
 * 动作提示）⇒ 单独成文件后 `BusinessObjectPage` 只管数据与动作。
 *
 * ⚠️ **面向非专家**：契约标识（对象代码 / 数据域 code / 本体类名）**保留**
 *    （要能反查接口或日志）⇒ 但**旁边必须给中文解释**（见 `businessObjectLabels.ts`）。
 */

import { QuestionCircleOutlined } from "@ant-design/icons";
import { Button, Popconfirm, Space, Tag, Tooltip, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import type { BusinessObject } from "../../types/businessObject";
import {
  explainDomain,
  explainGraphLabel,
  type Translate,
} from "./businessObjectLabels";

const { Text } = Typography;

/** 表头（标题 + 「这一列是什么」的说明）。
 *
 * ⚠️ 说明图标必须**键盘可达且有可读名称**：只靠鼠标悬停的话，
 *    读屏用户与键盘用户就完全拿不到「这一列是什么」。
 */
function columnTitle(label: string, hint: string): JSX.Element {
  return (
    <span>
      {label}
      <Text type="secondary" style={{ marginLeft: 4 }}>
        <Tooltip title={hint}>
          <span
            role="img"
            tabIndex={0}
            aria-label={hint}
            style={{ display: "inline-flex", cursor: "help" }}
          >
            <QuestionCircleOutlined />
          </span>
        </Tooltip>
      </Text>
    </span>
  );
}

/** 数据域的**可读标签**（中文名 + 原始 code；找不到就回退原值）。 */
function renderDomain(
  code: string,
  nameByCode: ReadonlyMap<string, string>,
  t: Translate,
): JSX.Element {
  const explained = explainDomain(code, nameByCode, t);
  return (
    <Space direction="vertical" size={0}>
      <Tag color="blue">{explained.label}</Tag>
      {explained.raw && explained.raw !== explained.label ? (
        <Text type="secondary" style={{ fontSize: 12 }}>
          {explained.raw}
        </Text>
      ) : null}
    </Space>
  );
}

/** 构表列。
 *
 * @param options.t 翻译函数。
 * @param options.nameByCode 数据域 code → 中文名。
 * @param options.canMaintain 是否具备维护权（无则不给写入口）。
 * @param options.onOpenDetail 进入详情（列表视图的代码链接）。
 * @param options.onEdit 编辑。
 * @param options.onDelete 删除。
 * @param options.detailSearch 详情链接查询后缀（保持视角上下文，旧链接为空）。
 */
export function buildBusinessObjectColumns(options: {
  t: Translate;
  nameByCode: ReadonlyMap<string, string>;
  canMaintain: boolean;
  onOpenDetail: (code: string) => void;
  onEdit: (row: BusinessObject) => void;
  onDelete: (code: string) => void;
  detailSearch?: string;
}): ColumnsType<BusinessObject> {
  const {
    t,
    nameByCode,
    canMaintain,
    onOpenDetail,
    onEdit,
    onDelete,
    detailSearch = "",
  } = options;
  return [
    {
      title: columnTitle(
        t("businessObject.columns.code"),
        t("businessObject.colHint.code"),
      ),
      dataIndex: "code",
      key: "code",
      render: (value: string) => (
        <Space direction="vertical" size={0}>
          <a
            href={`/business-objects/${encodeURIComponent(value)}${detailSearch}`}
            data-testid={`ont01-link-${value}`}
            data-ont01-code={value}
            onClick={(event) => {
              // ⌘/Ctrl 点击 = 新标签页打开：交给浏览器默认行为
              if (event.metaKey || event.ctrlKey || event.shiftKey) return;
              event.preventDefault();
              onOpenDetail(value);
            }}
          >
            {value}
          </a>
          <Text type="secondary" style={{ fontSize: 12 }}>
            {t("businessObject.identifiers.code")}
          </Text>
        </Space>
      ),
    },
    {
      title: columnTitle(
        t("businessObject.columns.name"),
        t("businessObject.colHint.name"),
      ),
      dataIndex: "name",
      key: "name",
    },
    {
      title: columnTitle(
        t("businessObject.columns.primaryDomain"),
        t("businessObject.colHint.primaryDomain"),
      ),
      dataIndex: "primaryDomainId",
      key: "primaryDomainId",
      render: (value: string) =>
        value ? renderDomain(value, nameByCode, t) : t("common.emDash"),
    },
    {
      title: columnTitle(
        t("businessObject.columns.attachedDomains"),
        t("businessObject.colHint.attachedDomains"),
      ),
      dataIndex: "attachedDomainIds",
      key: "attachedDomainIds",
      render: (values: string[]) =>
        values?.length ? (
          <Space direction="vertical" size={0}>
            {values.map((code) => {
              const explained = explainDomain(code, nameByCode, t);
              return (
                <Space direction="vertical" size={0} key={code}>
                  <Tag color="blue">{explained.label}</Tag>
                  {explained.raw && explained.raw !== explained.label ? (
                    <Text type="secondary" style={{ fontSize: 12 }}>
                      {explained.raw}
                    </Text>
                  ) : null}
                </Space>
              );
            })}
          </Space>
        ) : (
          t("common.emDash")
        ),
    },
    {
      title: columnTitle(
        t("businessObject.columns.graphLabel"),
        t("businessObject.colHint.graphLabel"),
      ),
      dataIndex: "graphLabel",
      key: "graphLabel",
      render: (value: string | null) => {
        const explained = explainGraphLabel(value, t);
        if (!explained.raw) return t("common.emDash");
        return (
          <Space direction="vertical" size={0}>
            <Text type="secondary" style={{ fontSize: 12 }}>
              {explained.label}
            </Text>
            <Tag>{explained.raw}</Tag>
          </Space>
        );
      },
    },
    {
      title: columnTitle(
        t("businessObject.columns.description"),
        t("businessObject.colHint.description"),
      ),
      dataIndex: "description",
      key: "description",
    },
    {
      title: columnTitle(t("common.actions"), t("businessObject.colHint.actions")),
      key: "actions",
      render: (_, row) =>
        canMaintain ? (
          <Space>
            <Tooltip title={t("businessObject.actionHint.edit")}>
              <Button size="small" onClick={() => onEdit(row)}>
                {t("common.edit")}
              </Button>
            </Tooltip>
            <Popconfirm
              title={t("businessObject.modal.confirmDelete", { code: row.code })}
              description={t("businessObject.actionHint.delete")}
              onConfirm={() => onDelete(row.code)}
            >
              <Tooltip title={t("businessObject.actionHint.delete")}>
                <Button size="small" danger>
                  {t("common.delete")}
                </Button>
              </Tooltip>
            </Popconfirm>
          </Space>
        ) : null,
    },
  ];
}
