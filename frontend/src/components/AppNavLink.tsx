/** 应用内导航链接：在 Router 内用 SPA ``<Link>``，不在 Router 内退化为 ``<a>``。
 *
 * 为什么要这个：不少页面测试直接 render 组件而不包 MemoryRouter；直接使用
 * react-router 的 ``Link`` 会在测试里抛 "useHref may be used only in context
 * of a Router"。用 ``useInRouterContext`` 分支即可两全。
 */

import type { CSSProperties, ReactNode } from "react";
import { Link, useInRouterContext } from "react-router-dom";

export interface AppNavLinkProps {
  to: string;
  children: ReactNode;
  testId?: string;
  className?: string;
  style?: CSSProperties;
  ariaLabel?: string;
}

export function AppNavLink({
  to,
  children,
  testId,
  className,
  style,
  ariaLabel,
}: AppNavLinkProps): JSX.Element {
  const inRouter = useInRouterContext();
  if (inRouter) {
    return (
      <Link
        to={to}
        data-testid={testId}
        className={className}
        style={style}
        aria-label={ariaLabel}
      >
        {children}
      </Link>
    );
  }
  return (
    <a
      href={to}
      data-testid={testId}
      className={className}
      style={style}
      aria-label={ariaLabel}
    >
      {children}
    </a>
  );
}
