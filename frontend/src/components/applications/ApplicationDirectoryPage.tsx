/** NAV-06 · 应用目录页（候选路由 `/applications`，由 NAV-03 统一挂接 App.tsx）。
 *
 * 设计要点（NAV-01 契约 §5/§11、任务书 §执行清单）：
 * - 目录是**授权入口聚合**：复用现有 `GET /api/v1/me/ai-applications`
 *   （经共享 `useAiAppDirectory` store，按身份隔离）与有效菜单叶；
 *   不新增权限码、不要求设计权限；
 * - 采购协同卡片由有效采购工作区叶码组合（默认 Copilot，无权取首个合法子页）；
 *   无授权无卡片；隐藏三项不会因聚合被注入；
 * - 开关矩阵：`ENABLE_AI_APPLICATIONS` 控制已发布应用与设计入口；
 *   `ENABLE_AGENT_ORCHESTRATION` 控制 Agent 编排/任务入口；
 * - 失败不冒充空结果：菜单失败 / 已发布应用失败 / 编排状态失败都显式报错并可重试；
 * - 可独立挂载：上层可传 `leaves`（NAV-03 新导航已按 E(user) 与开关过滤）与
 *   `flags`；未传 leaves 时回退现有 `/menu-config`（legacy），并只在必要时
 *   探测一次编排开关。
 */

import { useCallback, useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Alert, Button, Card, Empty, Space, Spin, Tag, Typography } from "antd";

import { useTranslation } from "../../i18n";
import { useMenuConfig } from "../../hooks/useMenuConfig";
import { useAiAppDirectory, type AiAppDirectoryView } from "../../hooks/useAiAppDirectory";
import { listOrchestrations } from "../../api/agentOrchestrationApi";
import { classifyAppError } from "../../utils/aiAppRuntime";
import { renderIcon } from "../common/menuIcons";
import HelpDrawer from "../common/HelpDrawer";
import CardSurface from "../common/CardSurface";
import type { MyAiApplicationItem } from "../../types/aiApplications";
import {
  buildApplicationDirectoryModel,
  hasOrchestrationLeaf,
  menuItemsToLeaves,
  type ApplicationFlags,
  type ApplicationLeafInput,
  type DirectoryEntryModel,
  type FlagState,
  type LeavesLoadStatus,
  type LeavesSource,
  type ProcurementCardModel,
  type ProcurementWorkspaceLeaf,
} from "./applicationDirectoryModel";

const { Title, Text } = Typography;

export interface ApplicationDirectoryPageProps {
  /**
   * 有效导航叶。
   *
   * - `navigation` 来源：直接可传 nav-v1 响应的 `Page[]`（字段结构兼容）；
   *   服务端已按「授权 ∩ 全祖先可见 ∩ 功能开关」过滤 ⇒ 叶在即有权且开关已开。
   * - `legacy` 来源：旧 `/menu-config` 两层菜单转换结果。
   */
  leaves?: readonly ApplicationLeafInput[];
  /** 叶来源：navigation（新导航已按开关过滤）/ legacy（旧 /menu-config）。 */
  leavesSource?: LeavesSource;
  /** 显式开关状态（仅 legacy 来源生效；navigation 以服务端 E(user) 为准）。 */
  flags?: ApplicationFlags;
  /**
   * `navigation` 来源的叶加载态（导航请求由上层持有）。
   * 缺省按 `leaves` 是否就绪推断（undefined ⇒ loading）。
   */
  leavesStatus?: LeavesLoadStatus;
  /** `navigation` 来源的加载失败详情（显式错误 + 重试，不冒充空结果）。 */
  leavesError?: string | null;
  /** `navigation` 来源加载失败后的重试回调。 */
  onRetryLeaves?: () => void;
}

const DISABLED_DIRECTORY: AiAppDirectoryView = {
  status: "disabled",
  items: [],
  total: 0,
  error: null,
  retry: async () => undefined,
};

interface OrchestrationFlagResult {
  state: FlagState;
  retry: () => void;
}

function useAgentOrchestrationFlag(args: {
  explicit?: boolean;
  leaves: readonly ApplicationLeafInput[];
  leavesSource: LeavesSource;
}): OrchestrationFlagResult {
  const { explicit, leaves, leavesSource } = args;
  const hasOrchLeaf = hasOrchestrationLeaf(leaves);
  const [probeState, setProbeState] = useState<FlagState>("pending");
  const [nonce, setNonce] = useState(0);
  const retry = useCallback(() => {
    setProbeState("pending");
    setNonce((value) => value + 1);
  }, []);

  useEffect(() => {
    if (explicit !== undefined) return;
    if (leavesSource !== "legacy") return;
    if (!hasOrchLeaf) return;
    let alive = true;
    listOrchestrations()
      .then(() => {
        if (alive) setProbeState("enabled");
      })
      .catch((error: unknown) => {
        if (!alive) return;
        const status = classifyAppError(error).status;
        setProbeState(status === 404 ? "disabled" : "error");
      });
    return () => {
      alive = false;
    };
  }, [explicit, leavesSource, hasOrchLeaf, nonce]);

  if (leavesSource === "navigation") {
    // 新导航 §5.1 已按 FLAG(row) 过滤：叶子在即开关开启，不按本地开关二次否决
    return { state: "enabled", retry };
  }
  if (explicit !== undefined) {
    return { state: explicit ? "enabled" : "disabled", retry };
  }
  if (!hasOrchLeaf) {
    return { state: "disabled", retry };
  }
  return { state: probeState, retry };
}

function aiFlagStateOf(directory: AiAppDirectoryView): FlagState {
  if (directory.status === "ready") return "enabled";
  if (directory.status === "loading" || directory.status === "idle") return "pending";
  if (directory.status === "error") return "error";
  return "disabled";
}

function DirectoryHeader(): JSX.Element {
  const { t } = useTranslation();
  return (
    <div
      style={{
        display: "flex",
        justifyContent: "space-between",
        alignItems: "flex-start",
        gap: 12,
        flexWrap: "wrap",
      }}
    >
      <div>
        <Title level={3} style={{ marginBottom: 0 }}>
          {t("applicationDirectory.title")}
        </Title>
        <Text type="secondary">{t("applicationDirectory.subtitle")}</Text>
      </div>
      <HelpDrawer
        title={t("ui02.help.title", { page: t("applicationDirectory.title") })}
        triggerAriaLabel={t("ui02.help.triggerLabel", {
          page: t("applicationDirectory.title"),
        })}
        triggerTestId="ui02-app-directory-help-trigger"
        drawerTestId="ui02-app-directory-help-content"
      >
        <Space direction="vertical" size={4} style={{ width: "100%" }}>
          <Text strong>{t("applicationDirectory.introTitle")}</Text>
          <Text>{t("applicationDirectory.introDescription")}</Text>
        </Space>
      </HelpDrawer>
    </div>
  );
}

function PublishedAppCard({
  app,
  onEnter,
}: {
  app: MyAiApplicationItem;
  onEnter: (appKey: string) => void;
}): JSX.Element {
  const { t } = useTranslation();
  return (
    <Card
      size="small"
      data-testid={`application-directory-app-${app.appKey}`}
      title={
        <Space wrap>
          <span>{app.appName}</span>
          <Tag>
            {t("applicationDirectory.published.version", {
              version: String(app.versionNo),
            })}
          </Tag>
        </Space>
      }
    >
      <Space direction="vertical" size={4} style={{ width: "100%" }}>
        <Text type="secondary">
          {app.description?.trim()
            ? app.description
            : t("applicationDirectory.published.noDescription")}
        </Text>
        <Text type="secondary" style={{ fontSize: 12 }}>
          {t("applicationDirectory.published.appKeyLabel", {
            appKey: app.appKey,
          })}
        </Text>
        <Button
          type="primary"
          title={t("applicationDirectory.published.enterHint")}
          data-testid={`application-directory-app-enter-${app.appKey}`}
          onClick={() => onEnter(app.appKey)}
        >
          {t("applicationDirectory.published.enter")}
        </Button>
      </Space>
    </Card>
  );
}

function PublishedSection({
  directory,
  onEnter,
}: {
  directory: AiAppDirectoryView;
  onEnter: (appKey: string) => void;
}): JSX.Element | null {
  const { t } = useTranslation();
  const hasCards = directory.status === "ready" && directory.items.length > 0;
  const isLoading = directory.status === "loading" || directory.status === "idle";
  const hasError = directory.status === "error";
  if (!hasCards && !isLoading && !hasError) return null;

  return (
    <section data-testid="application-directory-published">
      <Title level={4}>{t("applicationDirectory.sections.published")}</Title>
      {isLoading ? (
        <div data-testid="application-directory-published-loading">
          <Spin size="small" />{" "}
          <Text type="secondary">{t("applicationDirectory.publishedLoading")}</Text>
        </div>
      ) : null}
      {hasError ? (
        <Alert
          type="error"
          showIcon
          data-testid="application-directory-published-error"
          message={t("applicationDirectory.publishedError")}
          description={directory.error ? `错误详情：${directory.error}` : undefined}
          action={
            <Button
              size="small"
              data-testid="application-directory-published-retry"
              onClick={() => void directory.retry()}
            >
              {t("applicationDirectory.appsRetry")}
            </Button>
          }
        />
      ) : null}
      {hasCards ? (
        <Space direction="vertical" size="small" style={{ width: "100%" }}>
          <Text type="secondary">
            {t("applicationDirectory.published.total", {
              total: String(directory.total),
            })}
          </Text>
          {directory.items.map((app) => (
            <PublishedAppCard key={app.appKey} app={app} onEnter={onEnter} />
          ))}
        </Space>
      ) : null}
    </section>
  );
}

function ProcurementLeafTags({
  leaves,
}: {
  leaves: readonly ProcurementWorkspaceLeaf[];
}): JSX.Element {
  const { t } = useTranslation();
  return (
    <div>
      <Text type="secondary">{t("applicationDirectory.procurement.leavesLabel")}：</Text>
      {leaves.map((leaf) => (
        <Tag
          key={leaf.code}
          data-testid={`application-directory-procurement-leaf-${leaf.code}`}
        >
          {t(leaf.labelKey)}
        </Tag>
      ))}
    </div>
  );
}

function ProcurementCard({
  card,
  onEnter,
}: {
  card: ProcurementCardModel;
  onEnter: (path: string) => void;
}): JSX.Element {
  const { t } = useTranslation();
  return (
    <CardSurface
      data-testid="application-directory-procurement-card"
      header={
        <Space>
          {renderIcon("workflow")}
          <span>{t(card.nameKey)}</span>
        </Space>
      }
    >
      <Space direction="vertical" size={8} style={{ width: "100%" }}>
        <Text>{t(card.descriptionKey)}</Text>
        <Tag>
          {t("applicationDirectory.procurement.authorizedCount", {
            count: String(card.leaves.length),
          })}
        </Tag>
        <ProcurementLeafTags leaves={card.leaves} />
        <Button
          type="primary"
          title={t(card.descriptionKey)}
          data-testid="application-directory-procurement-enter"
          data-hint={t(card.descriptionKey)}
          onClick={() => onEnter(card.entryPath)}
        >
          {t("applicationDirectory.procurement.enter")}
        </Button>
      </Space>
    </CardSurface>
  );
}

function EntryCard({
  entry,
  onEnter,
}: {
  entry: DirectoryEntryModel;
  onEnter: (path: string) => void;
}): JSX.Element {
  const { t } = useTranslation();
  return (
    <Card
      size="small"
      data-testid={`application-directory-entry-${entry.code}`}
      title={
        <Space>
          {renderIcon(entry.iconCode)}
          <span>{t(entry.labelKey)}</span>
        </Space>
      }
    >
      <Space direction="vertical" size={4} style={{ width: "100%" }}>
        <Text type="secondary">{t(entry.descriptionKey)}</Text>
        <Button
          title={t(entry.descriptionKey)}
          data-testid={`application-directory-entry-open-${entry.code}`}
          data-hint={t(entry.descriptionKey)}
          onClick={() => onEnter(entry.path)}
        >
          {t("applicationDirectory.entries.enter")}
        </Button>
      </Space>
    </Card>
  );
}

function SingleEntrySection({
  testId,
  titleKey,
  entries,
  onEnter,
}: {
  testId: string;
  titleKey: string;
  entries: readonly DirectoryEntryModel[];
  onEnter: (path: string) => void;
}): JSX.Element {
  const { t } = useTranslation();
  return (
    <section data-testid={testId}>
      <Title level={4}>{t(titleKey)}</Title>
      <Space direction="vertical" size="small" style={{ width: "100%" }}>
        {entries.map((entry) => (
          <EntryCard key={entry.code} entry={entry} onEnter={onEnter} />
        ))}
      </Space>
    </section>
  );
}

function AgentSection({
  entries,
  orchestrationError,
  onRetry,
  onEnter,
}: {
  entries: readonly DirectoryEntryModel[];
  orchestrationError: boolean;
  onRetry: () => void;
  onEnter: (path: string) => void;
}): JSX.Element {
  const { t } = useTranslation();
  return (
    <section data-testid="application-directory-agents">
      <Title level={4}>{t("applicationDirectory.sections.agents")}</Title>
      {orchestrationError ? (
        <Alert
          type="error"
          showIcon
          style={{ marginBottom: 8 }}
          data-testid="application-directory-orchestration-error"
          message={t("applicationDirectory.orchestrationError")}
          action={
            <Button
              size="small"
              data-testid="application-directory-orchestration-retry"
              onClick={onRetry}
            >
              {t("applicationDirectory.orchestrationRetry")}
            </Button>
          }
        />
      ) : null}
      <Space direction="vertical" size="small" style={{ width: "100%" }}>
        {entries.map((entry) => (
          <EntryCard key={entry.code} entry={entry} onEnter={onEnter} />
        ))}
      </Space>
    </section>
  );
}

interface DirectoryContentProps {
  leaves: readonly ApplicationLeafInput[];
  leavesSource: LeavesSource;
  flags?: ApplicationFlags;
  aiDirectory: AiAppDirectoryView;
}

function DirectoryContent({
  leaves,
  leavesSource,
  flags,
  aiDirectory,
}: DirectoryContentProps): JSX.Element {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const orchestration = useAgentOrchestrationFlag({
    explicit: flags?.enableAgentOrchestration,
    leaves,
    leavesSource,
  });
  const aiState = aiFlagStateOf(aiDirectory);
  const model = useMemo(
    () =>
      buildApplicationDirectoryModel({
        leaves,
        leavesSource,
        aiApplications: aiState,
        agentOrchestration: orchestration.state,
      }),
    [leaves, leavesSource, aiState, orchestration.state],
  );
  // navigation 来源：服务端 E(user) 已按开关过滤，本地显式开关不得二次否决
  const aiEnabled =
    leavesSource === "navigation" ? true : flags?.enableAiApplications !== false;
  const isBusy =
    (aiEnabled &&
      (aiDirectory.status === "loading" || aiDirectory.status === "idle")) ||
    (orchestration.state === "pending" && hasOrchestrationLeaf(leaves));
  const hasError =
    (aiEnabled && aiDirectory.status === "error") ||
    orchestration.state === "error";
  const hasContent =
    (aiEnabled && aiDirectory.status === "ready" && aiDirectory.items.length > 0) ||
    model.procurement !== null ||
    model.designEntry !== null ||
    model.agentEntries.length > 0 ||
    model.researchEntries.length > 0;

  return (
    <Space
      direction="vertical"
      size="middle"
      style={{ width: "100%" }}
      data-testid="application-directory-page"
    >
      <DirectoryHeader />
      {aiEnabled ? (
        <PublishedSection
          directory={aiDirectory}
          onEnter={(appKey) => navigate(`/chat?appKey=${encodeURIComponent(appKey)}`)}
        />
      ) : null}
      {model.procurement ? (
        <section data-testid="application-directory-procurement">
          <Title level={4}>{t("applicationDirectory.sections.procurement")}</Title>
          <ProcurementCard card={model.procurement} onEnter={navigate} />
        </section>
      ) : null}
      {model.designEntry ? (
        <SingleEntrySection
          testId="application-directory-design"
          titleKey="applicationDirectory.sections.design"
          entries={[model.designEntry]}
          onEnter={navigate}
        />
      ) : null}
      {model.agentEntries.length > 0 || orchestration.state === "error" ? (
        <AgentSection
          entries={model.agentEntries}
          orchestrationError={orchestration.state === "error"}
          onRetry={orchestration.retry}
          onEnter={navigate}
        />
      ) : null}
      {model.researchEntries.length > 0 ? (
        <SingleEntrySection
          testId="application-directory-research"
          titleKey="applicationDirectory.sections.research"
          entries={model.researchEntries}
          onEnter={navigate}
        />
      ) : null}
      {!isBusy && !hasError && !hasContent ? (
        <div data-testid="application-directory-empty">
          <Empty description={t("applicationDirectory.empty")} />
        </div>
      ) : null}
    </Space>
  );
}

interface DirectoryWithAiAppsProps {
  leaves: readonly ApplicationLeafInput[];
  leavesSource: LeavesSource;
  flags?: ApplicationFlags;
}

function DirectoryWithPublished(props: DirectoryWithAiAppsProps): JSX.Element {
  const directory = useAiAppDirectory();
  return <DirectoryContent {...props} aiDirectory={directory} />;
}

function DirectoryWithAiApps(props: DirectoryWithAiAppsProps): JSX.Element {
  // legacy 开关显式关闭 ⇒ 不挂载已发布应用 hook（零请求、不显示空/错态）；
  // navigation 来源以服务端 E(user) 为准，不本地二次否决。
  if (
    props.leavesSource === "legacy" &&
    props.flags?.enableAiApplications === false
  ) {
    return <DirectoryContent {...props} aiDirectory={DISABLED_DIRECTORY} />;
  }
  return <DirectoryWithPublished {...props} />;
}

function LegacyMenuLoading(): JSX.Element {
  const { t } = useTranslation();
  return (
    <Space direction="vertical" data-testid="application-directory-page">
      <div data-testid="application-directory-loading">
        <Spin size="small" />{" "}
        <Text type="secondary">{t("applicationDirectory.loading")}</Text>
      </div>
    </Space>
  );
}

function LegacyMenuError({
  error,
  onRetry,
}: {
  error: string;
  onRetry: () => void;
}): JSX.Element {
  const { t } = useTranslation();
  return (
    <Space direction="vertical" data-testid="application-directory-page">
      <Alert
        type="error"
        showIcon
        data-testid="application-directory-menu-error"
        message={t("applicationDirectory.menuError")}
        description={error ? `错误详情：${error}` : undefined}
        action={
          <Button
            size="small"
            data-testid="application-directory-menu-retry"
            onClick={onRetry}
          >
            {t("applicationDirectory.retry")}
          </Button>
        }
      />
    </Space>
  );
}

function LegacyMenuDirectory({ flags }: { flags?: ApplicationFlags }): JSX.Element {
  const { sections, loading, error, reload } = useMenuConfig();
  const leaves = useMemo(
    () => menuItemsToLeaves(sections.flatMap((section) => section.children)),
    [sections],
  );
  if (loading) return <LegacyMenuLoading />;
  if (error) return <LegacyMenuError error={error} onRetry={reload} />;
  return <DirectoryWithAiApps leaves={leaves} leavesSource="legacy" flags={flags} />;
}

function LeavesLoading(): JSX.Element {
  const { t } = useTranslation();
  return (
    <Space direction="vertical" data-testid="application-directory-page">
      <div data-testid="application-directory-leaves-loading">
        <Spin size="small" />{" "}
        <Text type="secondary">{t("applicationDirectory.loading")}</Text>
      </div>
    </Space>
  );
}

function LeavesError({
  error,
  onRetry,
}: {
  error: string;
  onRetry?: () => void;
}): JSX.Element {
  const { t } = useTranslation();
  return (
    <Space direction="vertical" data-testid="application-directory-page">
      <Alert
        type="error"
        showIcon
        data-testid="application-directory-leaves-error"
        message={t("applicationDirectory.menuError")}
        description={error ? `错误详情：${error}` : undefined}
        action={
          onRetry ? (
            <Button
              size="small"
              data-testid="application-directory-leaves-retry"
              onClick={onRetry}
            >
              {t("applicationDirectory.retry")}
            </Button>
          ) : undefined
        }
      />
    </Space>
  );
}

function ControlledDirectory(
  props: ApplicationDirectoryPageProps,
): JSX.Element {
  const leaves = props.leaves ?? [];
  const status: LeavesLoadStatus =
    props.leavesStatus ?? (props.leaves === undefined ? "loading" : "ready");
  if (status === "loading") return <LeavesLoading />;
  if (status === "error") {
    return (
      <LeavesError
        error={props.leavesError ?? ""}
        onRetry={props.onRetryLeaves}
      />
    );
  }
  return (
    <DirectoryWithAiApps
      leaves={leaves}
      leavesSource={props.leavesSource ?? "legacy"}
      flags={props.flags}
    />
  );
}

/** 应用目录页入口：显式 leaves ⇒ 纯受控（零旧菜单请求）；否则回退旧 /menu-config。 */
export default function ApplicationDirectoryPage(
  props: ApplicationDirectoryPageProps,
): JSX.Element {
  const isControlled =
    props.leavesSource === "navigation" || props.leaves !== undefined;
  if (isControlled) {
    return <ControlledDirectory {...props} />;
  }
  return <LegacyMenuDirectory flags={props.flags} />;
}
