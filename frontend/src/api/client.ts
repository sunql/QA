import axios, { AxiosError, AxiosInstance, AxiosResponse } from "axios";
import type { MessageInstance } from "antd/es/message/interface";
import { API_BASE_URL, REQUEST_TIMEOUT_MS, DEFAULT_TENANT_ID } from "../config";
import type { ApiResponse } from "../types/common";
import { i18n } from "../i18n";
import {
  GLOBAL_ERROR_TOAST_KEY,
  formatGlobalErrorContent,
  recordGlobalError,
  resetGlobalErrorSnapshot,
} from "./globalErrorToast";
import { useAuthStore, clearPersistedAuth } from "../stores/authStore";
import { clearLastSessionIds } from "../stores/persistChatUiState";
import { notifyUserSwitch } from "../stores/userSwitch";

// 扩展 axios 请求配置：`silentErrors: true` 时响应拦截器**不弹全局错误 toast**，
// 由调用方自行提示。用于高频轮询接口（如内省 job 进度）——一次失联不该连弹 N 次
// 「网络异常」，也不该与页面自己的「连接中断」提示重复。
declare module "axios" {
  interface AxiosRequestConfig<D = any, P = any> {
    silentErrors?: boolean;
  }
}

// ---------------------------------------------------------------------------
// AppError interface — unified error shape for frontend error handling
// ---------------------------------------------------------------------------

/** Unified error shape: code + status + detail + details, extends Error. */
export interface AppError extends Error {
  code: string;
  status: number;
  detail?: unknown;
  /**
   * 结构化错误详情（后端 ErrorResponse 的 `details` 字段）。
   *
   * ⚠️ **必须保留**：领域异常的字段级清单（`details.errors[]`）与业务码
   * （`details.code`）都在这里；只读 `detail`（后端恒为 null）会把它们整体丢掉
   * ⇒ 页面只剩「HTTP 422」，用户无从定位是哪个字段、为什么。
   */
  details?: unknown;
}

/** 从任意结构里读字符串形态的业务码（`{code: "..."}`）。 */
function readErrorCode(value: unknown): string | undefined {
  if (typeof value !== "object" || value === null || !("code" in value)) {
    return undefined;
  }
  const code = (value as { code: unknown }).code;
  return typeof code === "string" && code ? code : undefined;
}

/**
 * Normalize any AxiosError into an AppError.
 *
 * Extracts `detail.code` from the backend response (Task 1.2 / 2.1 error code
 * definitions) so downstream consumers (e.g. LoginPage) can branch on the code
 * rather than parsing raw message strings.
 *
 * 纯归一化：401 的登录态清理（authStore → zustand persist 落盘）由响应拦截器负责，
 * 掉线重定向由 RequireAuth 软跳转负责，登录失败提示由 LoginPage toast 负责。
 * （fix/login-401-white-screen：旧实现在此处 window.location.href 硬跳
 * "/auth/login"——不存在的路由白屏，且页面卸载吃掉 LoginPage 的错误提示。）
 */
export function normalizeError(err: AxiosError<ApiResponse<unknown>>): AppError {
  const status = err.response?.status ?? 0;
  const body = err.response?.data as
    | { detail?: unknown; details?: unknown; error?: unknown }
    | undefined;
  const rawDetail = body?.detail;
  const details = body?.details;
  const detail = rawDetail ?? null;
  // 业务码：优先 `details.code`（领域异常口径，如 REVISION_CONFLICT），
  // 其次 `detail.code`（早期口径），都没有才是 UNKNOWN。
  const code = readErrorCode(details) ?? readErrorCode(rawDetail) ?? "UNKNOWN";
  // 后端 ErrorResponse(CamelModel) 的业务文案放在响应体顶层 `error`（字符串），
  // `detail` 恒为 null —— 只读 detail 会把「工具不存在：X」这类诊断丢掉，
  // 页面只能拿到 axios 的 "Request failed with status code 422"。
  // 取值优先级：detail 对象里的 message → 响应体顶层 error → 网络异常兜底 → axios 兜底文案。
  // 网络异常（status=0，即没有拿到任何 HTTP 响应）必须落到「网络异常，请稍后重试」：
  // toast 已经是这个文案，若 reject 的 Error 里换成 axios 兜底/Unknown error，
  // 页面 catch 后展示的文案就与 toast 不一致（2026-10-30 修复）。
  const bodyError = (err.response?.data as { error?: unknown } | undefined)?.error;
  const message =
    typeof rawDetail === "object" && rawDetail !== null && "message" in rawDetail
      ? String((rawDetail as { message: unknown }).message)
      : typeof bodyError === "string" && bodyError
        ? bodyError
        : status === 0
          ? i18n.t("errors.networkError")
          : err.message ?? "Unknown error";

  // Object.assign to a fresh Error — same pattern as brief GREEN
  const appErr: AppError = Object.assign(new Error(message), {
    code,
    status,
    detail,
    details,
  });

  return appErr;
}

// ---------------------------------------------------------------------------
// Message API holder
// ---------------------------------------------------------------------------

/**
 * antd message 实例的 holder。
 *
 * 拦截器在 module load 时就生效，不在 React 树里 —— 静态 ``import { message }
 * from "antd"`` 拿不到 App 上下文（动态主题），会在控制台报
 * "Static function can not consume context like dynamic theme"。
 *
 * 解法：把 ``messageApi`` 留成 holder，由 ``<App>`` 内部调 ``App.useApp()``
 * 拿到真实实例后，通过 ``setMessageApi`` 注入。Holder 在 App 挂载前是
 * ``null``，期间不弹提示以避免静默丢错；首屏请求靠调用方自己处理 toast。
 */
let messageApi: MessageInstance | null = null;

/**
 * 注入 antd message 实例。
 *
 * 传 `null` 表示卸载（测试里复位 holder 用）—— 复位后全局提示回到「不弹」
 * 的初始语义，不会误挂到上一个测试的实例上。
 */
export function setMessageApi(api: MessageInstance | null): void {
  messageApi = api;
}

/**
 * 弹**全局**错误提示（单槽位，DEV-16）。
 *
 * 后端断开瞬间有多个并发探针同时失败；旧实现对每个失败都弹一条 message，
 * antd 会把它们纵向堆叠（实测 13 条铺满工作区 ⇒ 遮挡内容）。
 * 现在用固定 antd `key`：同一条 notice 原地更新内容 ⇒ 同一时刻最多 1 条
 * 全局错误提示；同轮内的多条错误会计数（文案尾部 `×N`）并留控制台痕迹，
 * 错误既不被吞掉、也不堆成风暴。
 */
function showError(content: string): void {
  if (!messageApi) return;
  const snapshot = recordGlobalError(content);
  void messageApi.open({
    type: "error",
    content: formatGlobalErrorContent(content, snapshot.count),
    key: GLOBAL_ERROR_TOAST_KEY,
    onClose: () => resetGlobalErrorSnapshot(),
  });
}

/**
 * 给非 httpClient 路径（裸 axios.postForm 等）用的 toast 出口。
 * 这些路径不经过拦截器，要自己手动弹错。
 */
export function showMessageError(content: string): void {
  showError(content);
}

/** 401 但并非会话过期的凭证校验接口：改密接口的 401 = 旧密码校验失败，
 *  用户 token 仍有效——清登录态会把正在改密的人踢回 /login 且提示丢失
 *  （fix/login-401-white-screen 后续，2026-10-25）。由调用页自己 toast。 */
const CREDENTIAL_CHECK_URLS = ["/auth/me/password"];

function isCredentialCheckRequest(url: string | undefined): boolean {
  return CREDENTIAL_CHECK_URLS.some((u) => (url ?? "").includes(u));
}

/** 404 是**预期业务信号**、不该弹全局 toast 的 URL。
 *
 *  `GET /datasources/{id}/schema` 的 404 = 「该 owner 尚未缓存 schema」——
 *  调用方（ImportWizard）正是靠这个 404 触发一次 introspect 写缓存。
 *  拦截器无条件弹「请求失败 (HTTP 404)」会让用户以为流程出错，而它其实在正常推进
 *  （2026-11-25 本地实测：缓存 Schema 流程先看见 404 报错再看见内省结果）。
 *
 *  注意只放开 404：同 URL 的 401/403/5xx 仍照常提示（那些是真错误）。
 */
const EXPECTED_404_URLS = [/\/datasources\/\d+\/schema$/];

function isExpected404(url: string | undefined, status: number | undefined): boolean {
  if (status !== 404) return false;
  const path = (url ?? "").split("?")[0];
  return EXPECTED_404_URLS.some((re) => re.test(path));
}

// 创建带默认配置的 axios 实例
export function createHttpClient(): AxiosInstance {
  const instance = axios.create({
    baseURL: API_BASE_URL,
    timeout: REQUEST_TIMEOUT_MS,
    headers: {
      "Content-Type": "application/json",
      "X-Tenant-Id": DEFAULT_TENANT_ID,
    },
  });

  // 请求拦截：注入 Authorization: Bearer <token>（feat-user-auth）
  // token 不存在时不注入 —— stub 模式 / 登录页 / 公开端点。
  instance.interceptors.request.use((config) => {
    const token = useAuthStore.getState().token;
    if (token) {
      config.headers = config.headers ?? {};
      config.headers.Authorization = `Bearer ${token}`;
    }
    return config;
  });

  // 响应拦截：解包 ApiResponse 信封，失败时抛出 Error
  instance.interceptors.response.use(
    (response: AxiosResponse<ApiResponse<unknown>>) => {
      const body = response.data;
      if (body && typeof body === "object" && "success" in body) {
        if (!body.success) {
          const errMsg = body.error ?? i18n.t("errors.requestFailed");
          showError(errMsg);
          return Promise.reject(new Error(errMsg));
        }
        return { ...response, data: body.data };
      }
      return response;
    },
    (error: AxiosError<ApiResponse<unknown>>) => {
      const status = error.response?.status;
      const apiError = error.response?.data?.error;
      const apiDetail = (error.response?.data as { detail?: unknown } | undefined)?.detail;

      // 401：token 失效 / 未登录 → 清 store 触发重定向到 /login
      // 例外：凭证校验接口（改密）的 401 = 旧密码错，token 仍有效，不清登录态
      // 不弹 toast（避免每次跳转都弹"登录已失效"，已经准备重定向了）
      // 直接 setState 而非 logout()：拦截器是同步路径，不需要异步调 API
      // audit-fx-2.1：持久层也一并清了 —— zustand persist 会把 setState 的结果
      // 同步写回它自己的键（authStore.ts 的 persist name = "qa-system-auth"），
      // 那里面的 token 字段因此被置空 ⇒ 刷新页面不会把过期 token 恢复回来。
      // 2026-11-18：原先这里还有一行 `localStorage.removeItem("token")`，但全仓
      // 从来没有代码写过 `localStorage["token"]`（唯一写 token 的是 zustand persist），
      // 那行删的是不存在的键 = 死代码，已删除；持久层清理由上面那次 setState 负责。
      // 2026-11-18（评审补强）：setState 的落盘一步可能抛错（配额满 / 隐私模式）
      // —— 内存已清但磁盘仍是旧 token ⇒ 降级为直接删掉 persist 键（不依赖写盘能力）。
      // 兜底逻辑放在 authStore（持久层的所有者）里，本文件不直接碰 localStorage。
      // 守卫：src/tests/authTokenCleanupGuard.test.ts
      if (status === 401 && !isCredentialCheckRequest(error.config?.url)) {
        try {
          useAuthStore.setState({
            token: null,
            user: null,
            mustChangePassword: false,
          });
        } catch (persistError) {
          console.warn("[auth] 401 清理持久化登录态失败，已降级为删除 persist 键", persistError);
          clearPersistedAuth();
        }
        // 掉线也算换人：内存里的对话与恢复指针都属于那个已失效的登录会话。
        // 与 logout() 同口径，避免「此路径少清一处」的纵深缺口。
        clearLastSessionIds();
        notifyUserSwitch();
      }

      const errMsg =
        apiError ??
        (typeof apiDetail === "string" ? apiDetail : undefined) ??
        (status
          ? i18n.t("errors.requestFailedHttp", { status: String(status) })
          : i18n.t("errors.networkError"));
      // 401 不弹 toast —— 由 RequireAuth 或登录页处理；
      // 预期 404（如未缓存 schema）同理不弹，调用方靠 status 自行分支；
      // silentErrors（如轮询进度）也不弹，调用方自己控制提示节奏。
      if (
        status !== 401 &&
        !isExpected404(error.config?.url, status) &&
        !error.config?.silentErrors
      ) {
        // DEV-16：全局提示是**单槽位**（见 showError）⇒ 后端断开时 13 个并发
        // 失败只会占 1 个槽位。但错误不能因此不可诊断 ⇒ 每条被聚合的错误都写
        // 一条控制台痕迹（方法 / URL / 状态 / 文案），定位到具体哪个接口挂了。
        // eslint-disable-next-line no-console
        console.error(
          "[api] 请求失败",
          `${(error.config?.method ?? "get").toUpperCase()} ${error.config?.url ?? "(未知 URL)"}`,
          `status=${status ?? 0}`,
          errMsg,
        );
        showError(errMsg);
      }
      // audit-fx-3.3: use normalizeError to produce AppError with code + status + detail
      const normalized = normalizeError(error);
      return Promise.reject(normalized);
    }
  );

  return instance;
}

// 默认单例
export const httpClient = createHttpClient();
// 别名：feat-user-auth 的 auth.ts / authStore.ts 习惯用 apiClient；
// 旧 API（feature/kpi/dq 等）继续用 httpClient，指向同一实例。
export const apiClient = httpClient;
