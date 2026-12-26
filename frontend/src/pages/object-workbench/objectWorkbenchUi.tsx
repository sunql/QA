/**
 * 对象工作台的**界面构件**（表头说明 / 标识符旁注）。
 *
 * 单独成文件的理由：这些构件被 6 个面板共用（字段表 / 关系表 / 指标表 /
 * 治理表 / 知识表 / 能力表）⇒ 抽出来避免各处复制粘贴，也避免某个面板漏掉说明。
 *
 * ⚠️ 面向非本体专家：表头一律带「这一列是什么」的提示；契约标识符一律
 * **保留原键 + 旁注中文解释**（原键要能反查接口，不能替换掉）。
 */

import { QuestionCircleOutlined } from "@ant-design/icons";
import { Space, Tag, Tooltip, Typography } from "antd";

const { Text } = Typography;

/**
 * 表头（标题 + 「这一列是什么」的提示）。
 *
 * @param label 列标题（已走 i18n）。
 * @param hint 这一列是什么（已走 i18n）。
 */
export function columnTitle(label: string, hint: string): JSX.Element {
  return (
    <span>
      {label}
      <Text type="secondary" style={{ marginLeft: 4 }}>
        <Tooltip title={hint}>
          <QuestionCircleOutlined />
        </Tooltip>
      </Text>
    </span>
  );
}

/**
 * **契约标识符**徽标：**保留原键**（要能反查接口）+ **旁注中文类别**。
 *
 * ⚠️ 原键放在**独立元素**里（不是和中文拼在同一个文本节点）⇒
 * 既能一眼看出「这是什么」，又能按原键精确检索。
 */
export function IdentifierTag(props: {
  kindLabel: string;
  raw: string;
  color?: string;
  hint?: string;
}): JSX.Element {
  const { kindLabel, raw, color, hint } = props;
  const tag = (
    <Tag color={color}>
      <Text type="secondary" style={{ fontSize: 12 }}>
        {kindLabel}
      </Text>
      <Text>{` ${raw}`}</Text>
    </Tag>
  );
  return hint ? <Tooltip title={hint}>{tag}</Tooltip> : tag;
}

/**
 * 输入项的**字段名 + 归属模块**（规范 3.1）。
 *
 * @param label 字段名（已走 i18n）。
 * @param owner 归属模块说明（已走 i18n，如「命名 · 只影响界面怎么显示」）。
 */
export function ownedFieldLabel(label: string, owner: string): JSX.Element {
  return (
    <Space size={4}>
      <span>{label}</span>
      <Text type="secondary" style={{ fontSize: 12 }}>
        <Tooltip title={owner}>
          <QuestionCircleOutlined />
        </Tooltip>
      </Text>
    </Space>
  );
}
