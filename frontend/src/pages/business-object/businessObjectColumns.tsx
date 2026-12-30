/** 业务对象列表的**列定义**（每列带「这一列是什么」的说明 + 标识符旁注中文）。
 *
 * 拆成独立文件的理由：列定义带**渲染逻辑**（数据域中文化 / 标识符旁注 /
 * 动作提示）⇒ 单独成文件后 `BusinessObjectPage` 只管数据与动作。
 *
 * ⚠️ **面向非专家**：契约标识（对象代码 / 数据域 code / 本体类名）**保留**
 *    （要能反查接口或日志）⇒ 但**旁边必须给中文解释**（见 `businessObjectLabels.ts`）。
 *
 * ⚠️ **DEV-20 · 业务 / 技术字段分离**：上面的「保留契约标识」是**技术视角**的口径。
 *    业务视角下**对象代码 / 域码属技术字段**（UI-V08 §3.2：放详情技术区），
 *    ⇒ 由 `fieldScope` 决定是否展示；技术视角**不收窄**（字段照旧全在）。
 *
 * ⚠️ **C01 · 两视图一致**：列表新增「状态 / 责任部门 / 责任人」列，与卡片共用
 *    `businessObjectCardMeta.ts` 的同一套映射（责任各自独立、缺项「待维护」；
 *    发布状态按 B01 映射，未知保持未知）。图标签（本体类名）是有用业务标识 ⇒ 保留。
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
import {
  businessObjectStatusColor,
  formatBusinessObjectStatus,
  readBusinessObjectCardMeta,
} from "./businessObjectCardMeta";
import {
  isTechnicalFieldVisible,
  type BusinessObjectFieldScope,
} from "./businessObjectFieldVisibility";
import {
  BO_UI_TEXT,
  renderUiText,
  type UiLocale,
} from "./businessObjectUiText";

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

/** 进入详情的链接（列表视图的入口）。
 *
 * ⚠️ 业务视角下列表没有「对象代码」列 ⇒ **详情入口由名称承担**；
 *    技术视角仍由代码列承担（与改前一致）。
 */
function renderObjectLink(options: {
  code: string;
  label: string;
  detailSearch: string;
  onOpenDetail: (code: string) => void;
}): JSX.Element {
  const { code, label, detailSearch, onOpenDetail } = options;
  return (
    <a
      href={`/business-objects/${encodeURIComponent(code)}${detailSearch}`}
      data-testid={`ont01-link-${code}`}
      data-ont01-code={code}
      onClick={(event) => {
        // ⌘/Ctrl 点击 = 新标签页打开：交给浏览器默认行为
        if (event.metaKey || event.ctrlKey || event.shiftKey) return;
        event.preventDefault();
        onOpenDetail(code);
      }}
    >
      {label}
    </a>
  );
}

/** 数据域的**可读标签**（中文名 + 原始 code；找不到就回退原值）。
 *
 * @param showRawCode 是否展示原始 code（业务视角 = false ⇒ 只给中文名）。
 */
function renderDomain(
  code: string,
  nameByCode: ReadonlyMap<string, string>,
  t: Translate,
  showRawCode: boolean,
): JSX.Element {
  const explained = explainDomain(code, nameByCode, t);
  return (
    <Space direction="vertical" size={0}>
      <Tag color="blue">{explained.label}</Tag>
      {showRawCode && explained.raw && explained.raw !== explained.label ? (
        <Text type="secondary" style={{ fontSize: 12 }}>
          {explained.raw}
        </Text>
      ) : null}
    </Space>
  );
}

/** 缺失值渲染（「待维护」用辅助色区分，不伪造值）。 */
function renderMissingAware(value: string | null, pendingLabel: string): JSX.Element {
  if (!value) return <Text type="secondary">{pendingLabel}</Text>;
  return <span>{value}</span>;
}

/** 构表列。
 *
 * @param options.t 翻译函数。
 * @param options.nameByCode 数据域 code → 中文名。
 * @param options.canMaintain 是否具备维护权（无则不给写入口）。
 * @param options.fieldScope 字段作用域（业务 / 技术）；缺省 = 技术（保持改前口径）。
 * @param options.onOpenDetail 进入详情（列表视图的代码链接）。
 * @param options.onEdit 编辑。
 * @param options.onDelete 删除。
 * @param options.detailSearch 详情链接查询后缀（保持视角上下文，旧链接为空）。
 * @param options.locale 当前语言（新增列提示缺键时按语言兜底）。
 */
export function buildBusinessObjectColumns(options: {
  t: Translate;
  nameByCode: ReadonlyMap<string, string>;
  canMaintain: boolean;
  fieldScope?: BusinessObjectFieldScope;
  onOpenDetail: (code: string) => void;
  onEdit: (row: BusinessObject) => void;
  onDelete: (code: string) => void;
  detailSearch?: string;
  locale?: UiLocale | string;
}): ColumnsType<BusinessObject> {
  const {
    t,
    nameByCode,
    canMaintain,
    fieldScope = "technical",
    onOpenDetail,
    onEdit,
    onDelete,
    detailSearch = "",
    locale,
  } = options;
  const showTechnical = isTechnicalFieldVisible(fieldScope);
  const pendingLabel = t("nav05.objectCard.pending");

  /** 技术列：对象代码（仅技术视角）。 */
  const codeColumn: ColumnsType<BusinessObject>[number] = {
    title: columnTitle(
      t("businessObject.columns.code"),
      t("businessObject.colHint.code"),
    ),
    dataIndex: "code",
    key: "code",
    width: 100,
    render: (value: string) => (
      <Space direction="vertical" size={0}>
        {renderObjectLink({
          code: value,
          label: value,
          detailSearch,
          onOpenDetail,
        })}
        <Text type="secondary" style={{ fontSize: 12 }}>
          {t("businessObject.identifiers.code")}
        </Text>
      </Space>
    ),
  };

  const businessColumns: ColumnsType<BusinessObject> = [
    {
      title: columnTitle(
        t("businessObject.columns.name"),
        t("businessObject.colHint.name"),
      ),
      dataIndex: "name",
      key: "name",
      width: 140,
      // 长名称省略（完整值由 title 提供），避免表格行被长文本撑高。
      ellipsis: true,
      // 业务视角：没有「对象代码」列 ⇒ 名称承担详情入口（技术视角仍由代码列承担）。
      render: (value: string, row: BusinessObject) =>
        showTechnical ? (
          value
        ) : (
          renderObjectLink({
            code: row.code,
            label: value,
            detailSearch,
            onOpenDetail,
          })
        ),
    },
    {
      title: columnTitle(
        t("businessObject.columns.primaryDomain"),
        t("businessObject.colHint.primaryDomain"),
      ),
      dataIndex: "primaryDomainId",
      key: "primaryDomainId",
      width: 90,
      render: (value: string) =>
        value
          ? renderDomain(value, nameByCode, t, showTechnical)
          : t("common.emDash"),
    },
    {
      title: columnTitle(
        t("businessObject.columns.attachedDomains"),
        t("businessObject.colHint.attachedDomains"),
      ),
      dataIndex: "attachedDomainIds",
      key: "attachedDomainIds",
      width: 90,
      render: (values: string[]) =>
        values?.length ? (
          <Space direction="vertical" size={0}>
            {values.map((code) => (
              <Space direction="vertical" size={0} key={code}>
                {renderDomain(code, nameByCode, t, showTechnical)}
              </Space>
            ))}
          </Space>
        ) : (
          t("common.emDash")
        ),
    },
    {
      title: columnTitle(
        t("nav05.objectCard.status"),
        renderUiText(t, locale, BO_UI_TEXT.colHintStatus),
      ),
      key: "status",
      width: 84,
      render: (_, row) => {
        const meta = readBusinessObjectCardMeta(row);
        const label = formatBusinessObjectStatus(meta.status, t);
        const title = meta.releaseVersion
          ? `${t("nav05.objectCard.status")}：${label} · ${meta.releaseVersion}`
          : `${t("nav05.objectCard.status")}：${label}`;
        return (
          <Tag
            color={businessObjectStatusColor(meta.status)}
            title={title}
            data-testid={`ont01-list-status-${row.code}`}
          >
            {label}
          </Tag>
        );
      },
    },
    {
      title: columnTitle(
        renderUiText(t, locale, BO_UI_TEXT.columnsResponsibility),
        renderUiText(t, locale, BO_UI_TEXT.colHintResponsibility),
      ),
      key: "responsibility",
      width: 200,
      render: (_, row) => {
        const meta = readBusinessObjectCardMeta(row);
        return (
          <Space
            direction="vertical"
            size={0}
            data-testid={`ont01-list-responsibility-${row.code}`}
          >
            <span data-testid={`ont01-list-department-${row.code}`}>
              <Text type="secondary">
                {t("nav05.objectCard.responsibleDepartment")}：
              </Text>
              {renderMissingAware(meta.department, pendingLabel)}
            </span>
            <span data-testid={`ont01-list-user-${row.code}`}>
              <Text type="secondary">
                {t("nav05.objectCard.responsibility")}：
              </Text>
              {renderMissingAware(meta.user, pendingLabel)}
            </span>
          </Space>
        );
      },
    },
    {
      title: columnTitle(
        t("businessObject.columns.graphLabel"),
        t("businessObject.colHint.graphLabel"),
      ),
      dataIndex: "graphLabel",
      key: "graphLabel",
      width: 110,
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
      ellipsis: true,
    },
    {
      title: columnTitle(t("common.actions"), t("businessObject.colHint.actions")),
      key: "actions",
      width: 110,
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

  // 技术字段（对象代码列）只在技术视角出现；业务视角的列集不含任何技术列。
  return [...(showTechnical ? [codeColumn] : []), ...businessColumns];
}
