import { useEffect } from "react";
import { useAuthStore } from "../stores/authStore";

/**
 * 刷新后补回登录用户身份。
 *
 * `authStore` 的 persist `partialize` 只存 `token`（user 属于敏感/易漂移数据，不落盘），
 * 所以直接刷新页面后 `user === null`。所有按角色收敛的写入口（词条字典、本体指标等）
 * 都读 `user.roles` —— 不补这一步，管理员刷新一次就看不到写入口。
 *
 * 失败语义：`/auth/me` 的 401 已由 `apiClient` 响应拦截器统一清登录态（store 清空 →
 * `RequireAuth` 跳登录），这里只吞错，不重复弹提示。
 *
 * DEV-19（为什么依赖里要带 `identityRestoreNonce`）：后端断开期间这次
 * `/auth/me` 会失败 ⇒ `user` 仍是 `null`、`token` 也没变 ⇒ 依赖没变 ⇒
 * **永远不会**自动再试一次 ⇒ 后端恢复后身份回不来（头像「?」、用户名「—」、
 * 「新建业务对象」入口消失，恢复态停在只读外观）。
 * `requestIdentityRestore()`（失败态「重试」按钮）把计数 +1，本 effect
 * 重新跑 ⇒ 显式重试能真正把身份救回来。
 */
export function useRestoreUser(): void {
  const token = useAuthStore((s) => s.token);
  const user = useAuthStore((s) => s.user);
  const fetchMe = useAuthStore((s) => s.fetchMe);
  const identityRestoreNonce = useAuthStore((s) => s.identityRestoreNonce);

  useEffect(() => {
    if (token && !user) {
      void fetchMe().catch(() => {
        /* 拦截器已处理 401，此处不重复提示 */
      });
    }
  }, [token, user, fetchMe, identityRestoreNonce]);
}
