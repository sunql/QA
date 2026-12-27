/**
 * 对象工作台的**顶部说明块**与**页头身份区**。
 *
 * 为什么要抽出来：
 * - 顶部说明（《界面可用性与可理解性规范》2.1）是给**非本体专家**看的独立信息块，
 *   与数据加载无关 ⇒ 放页面文件里只会把文件撑大；
 * - 页头要展示 5 类**契约标识符**（对象代码 / 主数据域 / 本体类 / 责任部门 /
 *   主类版本）⇒ 每个都要**保留原键 + 旁注中文解释**，逻辑独立。
 */

import { Alert, Button, Space, Tag, Tooltip, Typography } from "antd";
import type { ObjectWorkbench, WorkbenchClass } from "../../types/objectWorkbench";
import { enumLabel, type Translate } from "./objectWorkbenchLabels";
import { IdentifierTag } from "./objectWorkbenchUi";

const { Text } = Typography;

export interface WorkbenchIntroProps {
  t: Translate;
}

/** 顶部说明：这页干什么 / 几步工作流 / 副作用边界。 */
export function WorkbenchIntro({ t }: WorkbenchIntroProps): JSX.Element {
  return (
    <Alert
      type="info"
      showIcon
      style={{ marginBottom: 12 }}
      message={t("objectWorkbench.intro.title")}
      description={
        <Space direction="vertical" size={2}>
          <Text>{t("objectWorkbench.intro.purpose")}</Text>
          <Text>{t("objectWorkbench.intro.analogy")}</Text>
          <Text>{t("objectWorkbench.intro.step1")}</Text>
          <Text>{t("objectWorkbench.intro.step2")}</Text>
          <Text>{t("objectWorkbench.intro.step3")}</Text>
          <Text strong>{t("objectWorkbench.intro.sideEffect")}</Text>
          <Text type="secondary">{t("objectWorkbench.intro.readOnly")}</Text>
        </Space>
      }
    />
  );
}

export interface WorkbenchIdentityProps {
  workbench: ObjectWorkbench;
  t: Translate;
  onBack?: () => void;
  onOpenWizard: () => void;
}

/** 页头身份区：对象名 + 契约标识符（保留原键 + 中文解释）。 */
export function WorkbenchIdentity({
  workbench,
  t,
  onBack,
  onOpenWizard,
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
