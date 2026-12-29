/**
 * NAV-05 · 数据中心视角上下文（由 NAV-03 外壳在路由内挂载）。
 *
 * 职责：
 * - 从服务端导航响应（contract.md §4）推导可用视角；或接受显式 `perspectives`；
 * - 从 URL `perspective` 解析当前视角（深链优先合法目标，单/双视角回落）；
 * - 提供 `switchTo`：保留查询参数、同一对象保留 code、目标不可见回落有权页面；
 * - 记住/恢复独立滚动容器位置（`[data-perspective-scroll]`）。
 *
 * 页面与局部组件通过 `useDataPerspective()` 消费；**不使用路由 hook** ⇒
 * 即使旧壳/单测未挂 Provider 也能安全渲染（perspective 为 null，保持原行为）。
 *
 * DEV-07：七中心壳内视角切换入口唯一在二级栏导航（UI-V04 §3.3/§5）。
 * 页内切换器让位时把「脏表单守卫」登记到本上下文，由导航切换器在切换前询问，
 * 避免移除页内入口后丢失未保存确认。
 */
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  type ReactNode,
} from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router-dom";
import {
  resolveActivePerspective,
  resolveCenterPerspectives,
  resolvePerspectiveSwitchTarget,
  type DataPerspective,
  type NavigationResponse,
} from "./dataPerspective";

export const PERSPECTIVE_SCROLL_STORAGE_KEY = "nav05:perspective-scroll";
export const PERSPECTIVE_SCROLL_SELECTOR = "[data-perspective-scroll]";

export interface DataPerspectiveContextValue {
  navigation: NavigationResponse | null;
  availablePerspectives: DataPerspective[];
  perspective: DataPerspective | null;
  requestedPerspective: string | null;
  fallbackApplied: boolean;
  isDualPerspective: boolean;
  switchTo: (target: DataPerspective) => void;
  getTargetHref: (target: DataPerspective) => string;
  /**
   * 登记「当前页面是否有未保存修改」的探测（页内切换器让位时委托给导航切换器）。
   * 返回取消登记函数（组件卸载时调用）。
   */
  registerDirtyChecker: (checker: () => boolean) => () => void;
  /** 当前页面是否有未保存修改（无登记探测时恒 false）。 */
  hasUnsavedChanges: () => boolean;
}

const DEFAULT_CONTEXT: DataPerspectiveContextValue = {
  navigation: null,
  availablePerspectives: [],
  perspective: null,
  requestedPerspective: null,
  fallbackApplied: false,
  isDualPerspective: false,
  switchTo: () => undefined,
  getTargetHref: () => "",
  registerDirtyChecker: () => () => undefined,
  hasUnsavedChanges: () => false,
};

const DataPerspectiveContext =
  createContext<DataPerspectiveContextValue | null>(null);

export interface DataPerspectiveProviderProps {
  navigation?: NavigationResponse | null;
  /** 显式可用视角覆盖（无导航响应时的独立挂载/测试）。 */
  perspectives?: DataPerspective[];
  children: ReactNode;
}

function readScrollTop(): { element: HTMLElement | null; top: number } {
  if (typeof document === "undefined") return { element: null, top: 0 };
  const element = document.querySelector(
    PERSPECTIVE_SCROLL_SELECTOR,
  ) as HTMLElement | null;
  if (element) return { element, top: element.scrollTop };
  return {
    element: null,
    top: typeof window !== "undefined" ? window.scrollY ?? 0 : 0,
  };
}

function rememberPerspectiveScroll(pathname: string): void {
  if (typeof window === "undefined") return;
  try {
    const { top } = readScrollTop();
    window.sessionStorage.setItem(
      PERSPECTIVE_SCROLL_STORAGE_KEY,
      JSON.stringify({ pathname, top }),
    );
  } catch {
    // sessionStorage 不可用（隐私模式/配额满）时忽略：不影响切换。
  }
}

function restorePerspectiveScroll(pathname: string): void {
  if (typeof window === "undefined") return;
  try {
    const raw = window.sessionStorage.getItem(PERSPECTIVE_SCROLL_STORAGE_KEY);
    if (!raw) return;
    const parsed = JSON.parse(raw) as { pathname?: string; top?: number };
    if (parsed.pathname !== pathname || typeof parsed.top !== "number") return;
    const { element } = readScrollTop();
    if (element) element.scrollTop = parsed.top;
    else if (parsed.top > 0 && typeof window.scrollTo === "function") {
      window.scrollTo(0, parsed.top);
    }
  } catch {
    // 非法存储内容忽略，不阻断页面渲染。
  }
}

export function DataPerspectiveProvider({
  navigation = null,
  perspectives,
  children,
}: DataPerspectiveProviderProps): JSX.Element {
  const location = useLocation();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  /** DEV-07：页内切换器让位时登记的脏表单探测（导航切换器切换前询问）。 */
  const dirtyCheckerRef = useRef<(() => boolean) | null>(null);

  const availablePerspectives = useMemo<DataPerspective[]>(() => {
    if (perspectives && perspectives.length > 0) {
      return perspectives.filter(
        (item, index) => perspectives.indexOf(item) === index,
      );
    }
    return resolveCenterPerspectives(navigation);
  }, [navigation, perspectives]);

  const requestedPerspective = searchParams.get("perspective");
  const resolution = useMemo(
    () => resolveActivePerspective(requestedPerspective, availablePerspectives),
    [requestedPerspective, availablePerspectives],
  );

  const getTargetHref = useCallback(
    (target: DataPerspective): string => {
      if (!availablePerspectives.includes(target)) return "";
      const resolved = resolvePerspectiveSwitchTarget(
        navigation,
        target,
        location.pathname,
        location.search,
      );
      return resolved.href;
    },
    [availablePerspectives, location.pathname, location.search, navigation],
  );

  const switchTo = useCallback(
    (target: DataPerspective): void => {
      if (!availablePerspectives.includes(target)) return;
      rememberPerspectiveScroll(location.pathname);
      const resolved = resolvePerspectiveSwitchTarget(
        navigation,
        target,
        location.pathname,
        location.search,
      );
      navigate(`${resolved.pathname}${resolved.search}`);
    },
    [availablePerspectives, location.pathname, location.search, navigate, navigation],
  );

  useEffect(() => {
    restorePerspectiveScroll(location.pathname);
  }, [location.pathname, location.search]);

  const registerDirtyChecker = useCallback(
    (checker: () => boolean): (() => void) => {
      dirtyCheckerRef.current = checker;
      return () => {
        if (dirtyCheckerRef.current === checker) dirtyCheckerRef.current = null;
      };
    },
    [],
  );

  const hasUnsavedChanges = useCallback((): boolean => {
    const checker = dirtyCheckerRef.current;
    if (!checker) return false;
    try {
      return checker();
    } catch (error) {
      // 探测失败按「有未保存修改」处理：宁可多问一次，也不静默丢弃用户输入。
      console.warn("[perspective] 未保存修改探测失败，按有未保存修改处理", error);
      return true;
    }
  }, []);

  const value = useMemo<DataPerspectiveContextValue>(
    () => ({
      navigation,
      availablePerspectives,
      perspective: resolution.perspective,
      requestedPerspective,
      fallbackApplied: resolution.fallbackApplied,
      isDualPerspective: availablePerspectives.length > 1,
      switchTo,
      getTargetHref,
      registerDirtyChecker,
      hasUnsavedChanges,
    }),
    [
      navigation,
      availablePerspectives,
      resolution.perspective,
      resolution.fallbackApplied,
      requestedPerspective,
      switchTo,
      getTargetHref,
      registerDirtyChecker,
      hasUnsavedChanges,
    ],
  );

  return (
    <DataPerspectiveContext.Provider value={value}>
      {children}
    </DataPerspectiveContext.Provider>
  );
}

/** 读取当前视角上下文；未挂 Provider 时返回安全缺省（perspective=null）。 */
export function useDataPerspective(): DataPerspectiveContextValue {
  return useContext(DataPerspectiveContext) ?? DEFAULT_CONTEXT;
}
