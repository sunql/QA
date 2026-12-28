/** NAV-06 · 采购协同工作区（局部导航壳 + 入口重定向）。
 *
 * 挂接方式（由 NAV-03 在 App.tsx 内统一接入；本包不改 App.tsx / 共享导航）：
 *   <Route path="procurement" element={<ProcurementWorkspaceLayout />}>
 *     <Route index element={<ProcurementWorkspaceRedirect />} />
 *     <Route path="copilot" element={<ProcurementCopilotPage />} />
 *     ... 其余旧路径原样保留（agents / pending-delivery / chase / rfq / bindings / knowledge）
 *   </Route>
 *
 * 语义：
 * - 局部导航只渲染**有效工作区叶**（按契约顺序）；无授权叶不渲染导航与子页；
 * - 保留旧路径：导航链接指向 /procurement/*；返回目录指向 /applications；
 * - 高亮按路径边界最长匹配：应用内深链（带 query/子路径）仍高亮对应子页，
 *   未知/未授权路径不高亮、不回落首个；
 * - 收藏复用现有收藏码（菜单 code）；与有效叶取交集 ⇒ 已撤权收藏不暴露；
 * - 失败不冒充空结果：legacy 菜单失败显示错误 + 重试。
 */

import { useCallback, useEffect, useMemo } from "react";
import type { ReactNode } from "react";
import { useLocation, useNavigate, Navigate, Outlet } from "react-router-dom";
import { Alert, Button, Result, Space, Spin, Typography, message } from "antd";
import { LeftOutlined, StarFilled, StarOutlined } from "@ant-design/icons";

import { useTranslation } from "../../i18n";
import { useMenuConfig } from "../../hooks/useMenuConfig";
import { useHomeFavorites } from "../../hooks/useHomeFavorites";
import { renderIcon } from "../common/menuIcons";
import {
  APPLICATION_DIRECTORY_PATH,
  menuItemsToLeaves,
  resolveActiveProcurementLeaf,
  resolveKnownProcurementLeafByPath,
  resolveProcurementEntryPath,
  resolveProcurementLeaves,
  type ApplicationLeafInput,
  type LeavesLoadStatus,
  type LeavesSource,
  type ProcurementWorkspaceLeaf,
} from "./applicationDirectoryModel";

const { Title, Text } = Typography;

export interface ProcurementWorkspaceProps {
  /** 有效导航叶（NAV-03 传入；缺省回退旧 /menu-config）。 */
  leaves?: readonly ApplicationLeafInput[];
  /** 叶来源（navigation = 服务端 E(user) 已过滤）；不影响局部导航口径。 */
  leavesSource?: LeavesSource;
  /**
   * `navigation`/受控叶加载态（导航请求由上层持有）。
   * 缺省按 `leaves` 是否就绪推断（undefined ⇒ loading）。
   */
  leavesStatus?: LeavesLoadStatus;
  /** 受控叶加载失败详情（显式错误 + 重试，不冒充无权）。 */
  leavesError?: string | null;
  /** 受控叶加载失败后的重试回调。 */
  onRetryLeaves?: () => void;
  /** 返回应用目录的目标路径（默认 /applications）。 */
  directoryPath?: string;
  /** 覆盖当前路径（测试/受控挂载用；缺省取 useLocation）。 */
  currentPath?: string;
  /** 收藏码（不传时走共享收藏 store）。 */
  favoriteCodes?: readonly string[];
  /** 收藏切换（不传时走共享收藏 store）。 */
  onToggleFavorite?: (code: string) => void;
  children?: ReactNode;
}

interface WorkspaceShellProps extends ProcurementWorkspaceProps {
  leaves: readonly ApplicationLeafInput[];
}

function BackToDirectory({
  directoryPath,
  testId,
}: {
  directoryPath: string;
  testId: string;
}): JSX.Element {
  const { t } = useTranslation();
  const navigate = useNavigate();
  return (
    <Button
      icon={<LeftOutlined />}
      title={t("applicationDirectory.backToDirectory")}
      data-testid={testId}
      onClick={() => navigate(directoryPath)}
    >
      {t("applicationDirectory.backToDirectory")}
    </Button>
  );
}

function WorkspaceTitle({ directoryPath }: { directoryPath: string }): JSX.Element {
  const { t } = useTranslation();
  return (
    <Space wrap align="center">
      <BackToDirectory directoryPath={directoryPath} testId="procurement-workspace-back" />
      <Title level={4} style={{ margin: 0 }}>
        {t("applicationDirectory.workspace.title")}
      </Title>
    </Space>
  );
}

interface NavItemProps {
  leaf: ProcurementWorkspaceLeaf;
  isActive: boolean;
  isFavorite: boolean;
  onNavigate: (path: string) => void;
  onToggleFavorite?: (code: string) => void;
}

function WorkspaceNavItem({
  leaf,
  isActive,
  isFavorite,
  onNavigate,
  onToggleFavorite,
}: NavItemProps): JSX.Element {
  const { t } = useTranslation();
  const name = t(leaf.labelKey);
  return (
    <Space size={2} align="center">
      <Button
        type={isActive ? "primary" : "default"}
        title={t(leaf.descriptionKey)}
        aria-current={isActive ? "page" : undefined}
        data-active={isActive ? "true" : "false"}
        data-workspace-leaf={leaf.code}
        data-testid={`procurement-workspace-nav-${leaf.code}`}
        data-hint={t(leaf.descriptionKey)}
        onClick={() => onNavigate(leaf.path)}
      >
        {renderIcon(leaf.iconCode)} {name}
      </Button>
      {onToggleFavorite ? (
        <Button
          type="text"
          size="small"
          aria-label={
            isFavorite
              ? t("applicationDirectory.workspace.favoriteRemove", { name })
              : t("applicationDirectory.workspace.favoriteAdd", { name })
          }
          aria-pressed={isFavorite}
          data-nav-favorite={leaf.code}
          data-testid={`procurement-workspace-favorite-${leaf.code}`}
          onClick={() => onToggleFavorite(leaf.code)}
        >
          {isFavorite ? <StarFilled /> : <StarOutlined />}
        </Button>
      ) : null}
    </Space>
  );
}

function WorkspaceNav({
  leaves,
  activeCode,
  favoriteSet,
  onNavigate,
  onToggleFavorite,
}: {
  leaves: readonly ProcurementWorkspaceLeaf[];
  activeCode: string | null;
  favoriteSet: ReadonlySet<string>;
  onNavigate: (path: string) => void;
  onToggleFavorite?: (code: string) => void;
}): JSX.Element {
  const { t } = useTranslation();
  return (
    <nav
      aria-label={t("applicationDirectory.workspace.navLabel")}
      data-testid="procurement-workspace-nav"
    >
      <Space wrap size={8}>
        {leaves.map((leaf) => (
          <WorkspaceNavItem
            key={leaf.code}
            leaf={leaf}
            isActive={activeCode === leaf.code}
            isFavorite={favoriteSet.has(leaf.code)}
            onNavigate={onNavigate}
            onToggleFavorite={onToggleFavorite}
          />
        ))}
      </Space>
    </nav>
  );
}

function WorkspaceNoAccess({ directoryPath }: { directoryPath: string }): JSX.Element {
  const { t } = useTranslation();
  return (
    <Space direction="vertical" size="middle" style={{ width: "100%" }}>
      <WorkspaceTitle directoryPath={directoryPath} />
      <div data-testid="procurement-workspace-no-access">
        <Result
          status="403"
          title={t("applicationDirectory.workspace.noAccessTitle")}
          subTitle={t("applicationDirectory.workspace.noAccessDescription")}
        />
      </div>
    </Space>
  );
}

function WorkspaceShell(props: WorkspaceShellProps): JSX.Element {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();
  const pathname = props.currentPath ?? location.pathname;
  const directoryPath = props.directoryPath ?? APPLICATION_DIRECTORY_PATH;
  const leaves = useMemo(
    () => resolveProcurementLeaves(props.leaves),
    [props.leaves],
  );
  const active = resolveActiveProcurementLeaf(pathname, leaves);
  const outOfScope =
    active === null &&
    resolveKnownProcurementLeafByPath(pathname) !== null;
  const favoriteSet = useMemo(
    () => new Set(props.favoriteCodes ?? []),
    [props.favoriteCodes],
  );

  return (
    <div data-testid="procurement-workspace">
      <Space direction="vertical" size="middle" style={{ width: "100%" }}>
        {leaves.length === 0 ? (
          <WorkspaceNoAccess directoryPath={directoryPath} />
        ) : (
          <>
            <WorkspaceTitle directoryPath={directoryPath} />
            <WorkspaceNav
              leaves={leaves}
              activeCode={active?.code ?? null}
              favoriteSet={favoriteSet}
              onNavigate={navigate}
              onToggleFavorite={props.onToggleFavorite}
            />
            {outOfScope ? (
              <Alert
                type="warning"
                showIcon
                data-testid="procurement-workspace-out-of-scope"
                message={t("applicationDirectory.workspace.outOfScope")}
              />
            ) : null}
            {props.children ?? <Outlet />}
          </>
        )}
      </Space>
    </div>
  );
}

type WithFavoritesProps = WorkspaceShellProps;

function WorkspaceWithStoreFavorites(props: WithFavoritesProps): JSX.Element {
  const { t } = useTranslation();
  const { loaded, ensureLoaded, codes, toggle } = useHomeFavorites();

  useEffect(() => {
    if (!loaded) void ensureLoaded();
  }, [loaded, ensureLoaded]);

  const handleToggle = useCallback(
    (code: string) => {
      void toggle(code).catch(() => {
        void message.error(t("applicationDirectory.workspace.favoriteError"));
      });
    },
    [toggle, t],
  );

  return (
    <WorkspaceShell {...props} favoriteCodes={codes} onToggleFavorite={handleToggle} />
  );
}

function WorkspaceWithFavorites(props: WithFavoritesProps): JSX.Element {
  if (props.favoriteCodes !== undefined || props.onToggleFavorite !== undefined) {
    return <WorkspaceShell {...props} />;
  }
  return <WorkspaceWithStoreFavorites {...props} />;
}

function WorkspaceRootShell({ children }: { children: ReactNode }): JSX.Element {
  return (
    <div data-testid="procurement-workspace">
      <Space direction="vertical" size="middle" style={{ width: "100%" }}>
        {children}
      </Space>
    </div>
  );
}

function LegacyMenuError({
  error,
  onRetry,
}: {
  error: string;
  onRetry?: () => void;
}): JSX.Element {
  const { t } = useTranslation();
  return (
    <Alert
      type="error"
      showIcon
      data-testid="procurement-workspace-error"
      message={t("applicationDirectory.menuError")}
      description={error ? `错误详情：${error}` : undefined}
      action={
        onRetry ? (
          <Button
            size="small"
            data-testid="procurement-workspace-retry"
            onClick={onRetry}
          >
            {t("applicationDirectory.retry")}
          </Button>
        ) : undefined
      }
    />
  );
}

function LegacyMenuWorkspace(props: ProcurementWorkspaceProps): JSX.Element {
  const { t } = useTranslation();
  const { sections, loading, error, reload } = useMenuConfig();
  const leaves = useMemo(
    () => menuItemsToLeaves(sections.flatMap((section) => section.children)),
    [sections],
  );

  if (loading) {
    return (
      <WorkspaceRootShell>
        <div data-testid="procurement-workspace-loading">
          <Spin size="small" />{" "}
          <Text type="secondary">{t("applicationDirectory.loading")}</Text>
        </div>
      </WorkspaceRootShell>
    );
  }
  if (error) {
    return (
      <WorkspaceRootShell>
        <LegacyMenuError error={error} onRetry={reload} />
      </WorkspaceRootShell>
    );
  }
  return <WorkspaceWithFavorites {...props} leaves={leaves} leavesSource="legacy" />;
}

function WorkspaceLoading(): JSX.Element {
  const { t } = useTranslation();
  return (
    <WorkspaceRootShell>
      <div data-testid="procurement-workspace-loading">
        <Spin size="small" />{" "}
        <Text type="secondary">{t("applicationDirectory.loading")}</Text>
      </div>
    </WorkspaceRootShell>
  );
}

/** 采购协同工作区布局（包住旧 /procurement/* 子路由；显式 leaves 时零旧菜单请求）。 */
export default function ProcurementWorkspaceLayout(
  props: ProcurementWorkspaceProps,
): JSX.Element {
  const isControlled =
    props.leavesSource === "navigation" || props.leaves !== undefined;
  if (!isControlled) {
    return <LegacyMenuWorkspace {...props} />;
  }
  const status: LeavesLoadStatus =
    props.leavesStatus ?? (props.leaves === undefined ? "loading" : "ready");
  if (status === "loading") return <WorkspaceLoading />;
  if (status === "error") {
    return (
      <WorkspaceRootShell>
        <LegacyMenuError
          error={props.leavesError ?? ""}
          onRetry={props.onRetryLeaves}
        />
      </WorkspaceRootShell>
    );
  }
  return (
    <WorkspaceWithFavorites
      {...props}
      leaves={props.leaves ?? []}
      leavesSource={props.leavesSource ?? "legacy"}
    />
  );
}

export interface ProcurementWorkspaceRedirectProps {
  leaves?: readonly ApplicationLeafInput[];
  /** 叶来源（navigation = 服务端 E(user) 已过滤）。 */
  leavesSource?: LeavesSource;
  /** 受控叶加载态；缺省按 `leaves` 是否就绪推断（undefined ⇒ loading）。 */
  leavesStatus?: LeavesLoadStatus;
  /** 受控叶加载失败详情（显式错误 + 重试，不冒充无权）。 */
  leavesError?: string | null;
  /** 受控叶加载失败后的重试回调。 */
  onRetryLeaves?: () => void;
  directoryPath?: string;
}

function RedirectWithLeaves({
  leaves,
  directoryPath,
}: {
  leaves: readonly ApplicationLeafInput[];
  directoryPath: string;
}): JSX.Element {
  const { t } = useTranslation();
  const entryPath = resolveProcurementEntryPath(leaves);
  if (entryPath !== null) {
    return <Navigate to={entryPath} replace />;
  }
  return (
    <Space direction="vertical" data-testid="procurement-workspace-redirect">
      <BackToDirectory
        directoryPath={directoryPath}
        testId="procurement-workspace-redirect-back"
      />
      <div data-testid="procurement-workspace-redirect-no-access">
        <Result
          status="403"
          title={t("applicationDirectory.redirect.noAccessTitle")}
          subTitle={t("applicationDirectory.redirect.noAccessDescription")}
        />
      </div>
    </Space>
  );
}

function LegacyRedirectError({
  error,
  onRetry,
}: {
  error: string;
  onRetry?: () => void;
}): JSX.Element {
  const { t } = useTranslation();
  return (
    <Alert
      type="error"
      showIcon
      data-testid="procurement-workspace-redirect-error"
      message={t("applicationDirectory.menuError")}
      description={error ? `错误详情：${error}` : undefined}
      action={
        onRetry ? (
          <Button
            size="small"
            data-testid="procurement-workspace-redirect-retry"
            onClick={onRetry}
          >
            {t("applicationDirectory.retry")}
          </Button>
        ) : undefined
      }
    />
  );
}

function LegacyMenuRedirect({
  directoryPath,
}: {
  directoryPath: string;
}): JSX.Element {
  const { t } = useTranslation();
  const { sections, loading, error, reload } = useMenuConfig();
  const leaves = useMemo(
    () => menuItemsToLeaves(sections.flatMap((section) => section.children)),
    [sections],
  );

  if (loading) {
    return (
      <div data-testid="procurement-workspace-redirect-loading">
        <Spin size="small" />{" "}
        <Text type="secondary">{t("applicationDirectory.redirect.checking")}</Text>
      </div>
    );
  }
  if (error) {
    return <LegacyRedirectError error={error} onRetry={reload} />;
  }
  return <RedirectWithLeaves leaves={leaves} directoryPath={directoryPath} />;
}

function RedirectLoading(): JSX.Element {
  const { t } = useTranslation();
  return (
    <div data-testid="procurement-workspace-redirect-loading">
      <Spin size="small" />{" "}
      <Text type="secondary">{t("applicationDirectory.redirect.checking")}</Text>
    </div>
  );
}

/** 工作区根入口重定向：默认 Copilot，无权时首个合法子页；无授权叶给 403（不重定向）。 */
export function ProcurementWorkspaceRedirect(
  props: ProcurementWorkspaceRedirectProps,
): JSX.Element {
  const directoryPath = props.directoryPath ?? APPLICATION_DIRECTORY_PATH;
  const isControlled =
    props.leavesSource === "navigation" || props.leaves !== undefined;
  if (isControlled) {
    const status: LeavesLoadStatus =
      props.leavesStatus ?? (props.leaves === undefined ? "loading" : "ready");
    if (status === "loading") return <RedirectLoading />;
    if (status === "error") {
      return (
        <LegacyRedirectError
          error={props.leavesError ?? ""}
          onRetry={props.onRetryLeaves}
        />
      );
    }
    return (
      <RedirectWithLeaves
        leaves={props.leaves ?? []}
        directoryPath={directoryPath}
      />
    );
  }
  return <LegacyMenuRedirect directoryPath={directoryPath} />;
}
