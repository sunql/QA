/** AI 应用 · **字段归属标注**（让用户知道「填的东西归哪个模块管」）。
 *
 * 规范来源：《界面可用性与可理解性规范》§3.1 —— 每个输入项都要标归属模块，
 * 并把「留空会怎样」写在字段旁。
 *
 * 单独成文件：向导（`AiAppDesignerWizard.tsx`）已接近 800 行上限，
 * 新增内容不再往里塞。
 */
import type { ReactNode } from "react";
import { Space, Tag, Tooltip, Typography } from "antd";
import { useTranslation } from "../../i18n";

export interface AiAppFieldGuideProps {
  /** 字段中文名（如「本体对象」）。 */
  label: string;
  /** 归属模块 key（`aiApplications.modules.<key>`）。 */
  module: string;
  /** 补充说明（「留空 = 全部组织」「依赖已选指标」…）。 */
  hint?: string;
  /** 字段本体（由调用方渲染）。 */
  children?: ReactNode;
}

export default function AiAppFieldGuide({
  label,
  module,
  hint,
  children,
}: AiAppFieldGuideProps) {
  const { t } = useTranslation();
  const moduleKey = `aiApplications.modules.${module}`;
  const translated = t(moduleKey);
  const moduleText = translated === moduleKey ? module : translated;
  return (
    <div data-module={module}>
      <Space size={6} wrap align="center">
        <Typography.Text strong>{label}</Typography.Text>
        <Tooltip title={t("aiApplications.fieldGuide.moduleTip")}>
          <Tag color="blue">{moduleText}</Tag>
        </Tooltip>
      </Space>
      {hint ? (
        <Typography.Text type="secondary" style={{ display: "block" }}>
          {hint}
        </Typography.Text>
      ) : null}
      {children}
    </div>
  );
}
