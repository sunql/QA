/**
 * 对象工作台的**顶部说明块**与**页头身份区**。
 *
 * 为什么要抽出来：
 * - 顶部说明（《界面可用性与可理解性规范》2.1）是给**非本体专家**看的独立信息块，
 *   与数据加载无关 ⇒ 放页面文件里只会把文件撑大；
 * - 页头要展示 5 类**契约标识符**（对象代码 / 主数据域 / 本体类 / 责任部门 /
 *   主类版本）⇒ 每个都要**保留原键 + 旁注中文解释**，逻辑独立。
 */

import type { ReactNode } from "react";
import { Alert, Button, Space, Tag, Tooltip, Typography } from "antd";
import type { ObjectWorkbench, WorkbenchClass } from "../../types/objectWorkbench";
import { enumLabel, type Translate } from "./objectWorkbenchLabels";
import { IdentifierTag } from "./objectWorkbenchUi";

const { Text } = Typography;

export interface WorkbenchIntroProps {
  t: Translate;
}

/** 使用帮助抽屉正文（UI-02）：用途 / 类比 / 三步（原文与顺序不变）。 */
export function WorkbenchHelpContent({ t }: WorkbenchIntroProps): JSX.Element {
  return (
    <Space direction="vertical" size={4} style={{ width: "100%" }}>
      <Text strong>{t("objectWorkbench.intro.title")}</Text>
      <Text>{t("objectWorkbench.intro.purpose")}</Text>
      <Text type="secondary">{t("objectWorkbench.intro.analogy")}</Text>
      <Text>{t("objectWorkbench.intro.step1")}</Text>
      <Text>{t("objectWorkbench.intro.step2")}</Text>
      <Text>{t("objectWorkbench.intro.step3")}</Text>
    </Space>
  );
}

/** 副作用边界与只读分区说明（UI-02 拆分）：执行后果留在操作附近，不依赖帮助。 */
export function WorkbenchBoundaryNotice({ t }: WorkbenchIntroProps): JSX.Element {
  return (
    <Alert
      type="info"
      showIcon
      data-testid="ui02-workbench-boundary"
      style={{ marginBottom: 12 }}
      message={t("objectWorkbench.intro.sideEffect")}
      description={t("objectWorkbench.intro.readOnly")}
    />
  );
}

export interface WorkbenchIdentityProps {
  workbench: ObjectWorkbench;
  t: Translate;
  onBack?: () => void;
  onOpenWizard: () => void;
  /** 标题区右侧的额外插槽（UI-02：使用帮助入口）。 */
  helpSlot?: ReactNode;
}

/** 页头身份区：对象名 + 契约标识符（保留原键 + 中文解释）。 */
export function WorkbenchIdentity({
  workbench,
  t,
  onBack,
  onOpenWizard,
  helpSlot,
}: WorkbenchIdentityProps): JSX.Element {
  const headerClass: WorkbenchClass | undefined = workbench.classes.find(
    (item) => item.role === "HEADER",
  );
  return (
    <div
      style={{
        display: "flex",
        justifyContent: "space-between",
        alignItems: "flex-start",
        gap: 16,
        flexWrap: "wrap",
      }}
    >
      <Space direction="vertical" size={2}>
        <Space size={8} wrap>
          <h2 style={{ margin: 0 }}>{workbench.name}</h2>
          <IdentifierTag
            kindLabel={t("objectWorkbench.idKind.objectCode")}
            raw={workbench.code}
            hint={t("objectWorkbench.listIntro.cardCode")}
          />
          {!workbench.bound ? (
            <Tag color="orange">{t("objectWorkbench.unbound")}</Tag>
          ) : null}
        </Space>
        <Space size={8} wrap>
          <IdentifierTag
            kindLabel={t("objectWorkbench.idKind.domainCode")}
            raw={workbench.primaryDomainId}
            color="blue"
            hint={t("objectWorkbench.listIntro.cardDomain")}
          />
          {headerClass ? (
            <IdentifierTag
              kindLabel={t("objectWorkbench.idKind.className")}
              raw={headerClass.className}
              color="cyan"
              hint={t("objectWorkbench.idKind.className")}
            />
          ) : null}
          {headerClass?.objectType ? (
            <Tag>{enumLabel(t, "objectType", headerClass.objectType)}</Tag>
          ) : null}
          {headerClass?.objectOwner ? (
            <Tag>{headerClass.objectOwner}</Tag>
          ) : null}
          <Tooltip title={t("objectWorkbench.version.classVersion")}>
            <Tag>
              {t("objectWorkbench.version.classVersion")}
              {` v${headerClass?.version ?? "-"}`}
            </Tag>
          </Tooltip>
          {workbench.graphLabel ? (
            <Tooltip title={t("objectWorkbench.listIntro.cardGraph")}>
              <Tag>{workbench.graphLabel}</Tag>
            </Tooltip>
          ) : null}
        </Space>
      </Space>
      <Space wrap>
        {helpSlot}
        {onBack ? (
          <Button onClick={onBack}>{t("objectWorkbench.back")}</Button>
        ) : null}
        <Tooltip title={t("objectWorkbench.actionHint.wizard")}>
          <Button onClick={onOpenWizard}>{t("objectWorkbench.openWizard")}</Button>
        </Tooltip>
      </Space>
    </div>
  );
}
