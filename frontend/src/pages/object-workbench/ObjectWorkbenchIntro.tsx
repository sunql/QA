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
import PageHeader from "../../components/layout/PageHeader";
import type { ObjectWorkbench, WorkbenchClass } from "../../types/objectWorkbench";
import type { BusinessObject } from "../../types/businessObject";
import {
  businessObjectStatusColor,
  formatBusinessObjectStatus,
  readBusinessObjectCardMeta,
} from "../business-object/businessObjectCardMeta";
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
  /** C01：与列表/卡片同一份契约（状态 / 责任部门 / 责任人）；缺省不展示。 */
  summary?: BusinessObject | null;
  t: Translate;
  onBack?: () => void;
  onOpenWizard: () => void;
  /**
   * Q4-C02：建模向导写面闸门（**与服务端同口径**：角色含 admin）。
   * 服务端 `POST /ontology/classes|properties` 是 `requireAdmin`（403 fail-closed），
   * ⇒ 只读身份不该看见这个入口（Q4-C02 验收：「普通账号看不到管理员建模向导」）。
   * 与工作台**列表**页 `canMaintainObjects`（角色含 admin）**同一条闸门**。
   */
  canModel?: boolean;
  /** 标题区右侧的额外插槽（UI-02：使用帮助入口）。 */
  helpSlot?: ReactNode;
}

/** 页头身份区：对象名 + 契约标识符（保留原键 + 中文解释）。 */
export function WorkbenchIdentity({
  workbench,
  summary = null,
  t,
  onBack,
  onOpenWizard,
  canModel = true,
  helpSlot,
}: WorkbenchIdentityProps): JSX.Element {
  const headerClass: WorkbenchClass | undefined = workbench.classes.find(
    (item) => item.role === "HEADER",
  );
  const summaryMeta = summary ? readBusinessObjectCardMeta(summary) : null;
  const summaryStatusLabel = summaryMeta
    ? formatBusinessObjectStatus(summaryMeta.status, t)
    : "";
  const summaryStatusTitle =
    summaryMeta && summaryMeta.releaseVersion
      ? `${t("nav05.objectCard.status")}：${summaryStatusLabel} · ${summaryMeta.releaseVersion}`
      : `${t("nav05.objectCard.status")}：${summaryStatusLabel}`;
  const pendingLabel = t("nav05.objectCard.pending");
  return (
    <PageHeader
      title={workbench.name}
      actions={
        <Space wrap>
          {helpSlot}
          {onBack ? (
            <Button onClick={onBack}>{t("objectWorkbench.back")}</Button>
          ) : null}
          {canModel ? (
            <Tooltip title={t("objectWorkbench.actionHint.wizard")}>
              <Button onClick={onOpenWizard}>
                {t("objectWorkbench.openWizard")}
              </Button>
            </Tooltip>
          ) : null}
        </Space>
      }
      toolbar={
        <Space direction="vertical" size={4} style={{ width: "100%" }}>
          <Space size={8} wrap>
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
            {summaryMeta ? (
              <>
                <Tooltip title={summaryStatusTitle}>
                  <Tag
                    color={businessObjectStatusColor(summaryMeta.status)}
                    data-testid="workbench-publish-status"
                  >
                    {t("nav05.objectCard.status")}：{summaryStatusLabel}
                  </Tag>
                </Tooltip>
                <Tag data-testid="workbench-responsible-department">
                  {t("nav05.objectCard.responsibleDepartment")}：
                  {summaryMeta.department ?? pendingLabel}
                </Tag>
                <Tag data-testid="workbench-responsible-user">
                  {t("nav05.objectCard.responsibility")}：
                  {summaryMeta.user ?? pendingLabel}
                </Tag>
              </>
            ) : null}
          </Space>
        </Space>
      }
    />
  );
}
