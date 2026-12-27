/** APP-02 · 应用模式会话与请求调度（R7 / R9）。
 *
 * 与通用 `chatStore` **完全分离**：不继承通用历史、不伪造 datasourceId、不复用通用 SSE。
 * 调度顺序严格为 `GET resolve → POST sessions → POST query`；会话只在用户实际
 * 发起提问时创建（loading 同步置位防双击/重渲染重复建会）。
 *
 * 并发与恢复边界：
 * - 切换应用 / 切换会话 / 新建会话 / 换人时 abort 在途请求并递增代次，迟到回包丢弃；
 * - 查询结果不明（超时/网络错误）时优先按会话运行索引读取已知运行，**禁止盲目
 *   重复 POST**；失败不自动改走通用问答；
 * - 恢复只读（GET session / runs / run / evidence），不新增运行；沿用原版本快照，
 *   版本失效显式提示新建；撤权/资源失效立即清空受限内容并重验。
 */

import { create } from "zustand";

import {
  createMyAiApplicationSession,
  getMyAiApplicationRun,
  getMyAiApplicationRunEvidence,
  getMyAiApplicationSession,
  listMyAiApplicationRuns,
  listMyAiApplicationSessions,
  queryMyAiApplication,
  resolveMyAiApplication,
} from "../api/aiApplications";
import { i18n } from "../i18n";
import type {
  AiApplicationResolve,
  AiApplicationRun,
  AiApplicationRunIndexItem,
  AiApplicationSession,
  AiApplicationSessionIndexItem,
} from "../types/aiApplications";
import {
  citationsOf,
  classifyAppError,
  mapRunToAssistantFields,
  type AiAppMessageView,
} from "../utils/aiAppRuntime";
import { useAiAppDirectoryStore } from "./aiAppDirectoryStore";
import { onUserSwitch } from "./userSwitch";

export type AiAppChatStatus = "idle" | "resolving" | "ready" | "unavailable" | "error";

export interface AiAppChatState {
  appKey: string | null;
  app: AiApplicationResolve | null;
  status: AiAppChatStatus;
  resolveErrorCode: string | null;
  resolveErrorStatus: number | null;
  resolveErrorMessage: string | null;
  sessionId: string | null;
  session: AiApplicationSession | null;
  messages: AiAppMessageView[];
  loading: boolean;
  error: string | null;
  notice: string | null;
  restoreErrorCode: string | null;
  historySessions: AiApplicationSessionIndexItem[];
  historyTotal: number;
  historyLoading: boolean;
  historyError: string | null;
  restoring: boolean;
  selectApp: (appKey: string) => Promise<void>;
  retryResolve: () => Promise<void>;
  clearToGeneral: () => void;
  send: (question: string) => Promise<void>;
  startNewSession: () => void;
  loadHistory: (options?: { append?: boolean }) => Promise<void>;
  restoreSession: (sessionId: string) => Promise<void>;
  reset: () => void;
}

const HISTORY_PAGE_SIZE = 20;
const RESTORE_RUN_LIMIT = 50;

let appRequestGen = 0;
let activeController: AbortController | null = null;
let messageCounter = 0;

function nextMessageId(prefix: string): string {
  messageCounter += 1;
  return `${prefix}-${messageCounter}-${Date.now()}`;
}

function abortActive(): void {
  activeController?.abort();
  activeController = null;
}

function beginRequest(): { gen: number; signal: AbortSignal } {
  abortActive();
  activeController = new AbortController();
  appRequestGen += 1;
  return { gen: appRequestGen, signal: activeController.signal };
}

function cancelRequests(): number {
  abortActive();
  appRequestGen += 1;
  return appRequestGen;
}

function patchMessageById(
  messages: AiAppMessageView[],
  id: string,
  patch: Partial<AiAppMessageView>,
): AiAppMessageView[] {
  return messages.map((msg) => (msg.id === id ? { ...msg, ...patch } : msg));
}

function emptyState(): Pick<
  AiAppChatState,
  | "appKey"
  | "app"
  | "status"
  | "resolveErrorCode"
  | "resolveErrorStatus"
  | "resolveErrorMessage"
  | "sessionId"
  | "session"
  | "messages"
  | "loading"
  | "error"
  | "notice"
  | "restoreErrorCode"
  | "historySessions"
  | "historyTotal"
  | "historyLoading"
  | "historyError"
  | "restoring"
> {
  return {
    appKey: null,
    app: null,
    status: "idle",
    resolveErrorCode: null,
    resolveErrorStatus: null,
    resolveErrorMessage: null,
    sessionId: null,
    session: null,
    messages: [],
    loading: false,
    error: null,
    notice: null,
    restoreErrorCode: null,
    historySessions: [],
    historyTotal: 0,
    historyLoading: false,
    historyError: null,
    restoring: false,
  };
}

function unavailablePatch(classified: ReturnType<typeof classifyAppError>) {
  return {
    app: null,
    status: "unavailable" as const,
    resolveErrorCode: classified.code ?? null,
    resolveErrorStatus: classified.status ?? null,
    resolveErrorMessage: classified.message,
    sessionId: null,
    session: null,
    messages: [],
    loading: false,
    error: null,
    notice: null,
    restoring: false,
    historySessions: [],
    historyTotal: 0,
    historyLoading: false,
    historyError: null,
  };
}

function runToMessages(
  run: AiApplicationRun,
  fallbackQuestion: string | null,
  sessionId: string | null,
): AiAppMessageView[] {
  const question = run.question ?? fallbackQuestion;
  const questionMissing = !question || !question.trim();
  const userMessage: AiAppMessageView = {
    id: nextMessageId("u"),
    role: "user",
    content: questionMissing ? "" : String(question),
    question: question ?? null,
    questionMissing,
    restored: true,
  };
  const mapped = mapRunToAssistantFields(run);
  const assistantMessage: AiAppMessageView = {
    ...mapped,
    id: nextMessageId("a"),
    role: "assistant",
    content: mapped.content ?? "",
    question: question ?? null,
    sessionId,
    restored: true,
  };
  return [userMessage, assistantMessage];
}

async function fetchEvidenceOrThrow(
  gen: number,
  appKey: string,
  runId: string,
  signal: AbortSignal,
  onAttach: (citations: ReturnType<typeof citationsOf>, locator: Record<string, unknown> | null) => void,
): Promise<void> {
  try {
    const evidence = await getMyAiApplicationRunEvidence(appKey, runId, { signal });
    if (gen !== appRequestGen) return;
    onAttach(citationsOf(evidence), evidence.evidenceLocator ?? null);
  } catch (err) {
    if (gen !== appRequestGen) return;
    const classified = classifyAppError(err);
    if (classified.isAbort) return;
    if (classified.isRestricted || classified.isVersionUnavailable) throw err;
    // 非权限类证据失败不阻塞回答展示（明确留空，不伪造引用）
  }
}

export const useAiAppChatStore = create<AiAppChatState>()((set, get) => ({
  ...emptyState(),

  selectApp: async (appKey) => {
    const key = appKey.trim();
    const { gen, signal } = beginRequest();
    const catalogItem = useAiAppDirectoryStore
      .getState()
      .items.find((item) => item.appKey === key);
    set({
      ...emptyState(),
      appKey: key,
      status: "resolving",
    });
    try {
      const resolved = await resolveMyAiApplication(key, { signal });
      if (gen !== appRequestGen) return;
      const notice =
        catalogItem && catalogItem.versionNo !== resolved.versionNo
          ? i18n.t("aiApp.notice.versionChanged", {
              from: String(catalogItem.versionNo),
              to: String(resolved.versionNo),
            })
          : null;
      set({ app: resolved, status: "ready", notice });
    } catch (err) {
      if (gen !== appRequestGen) return;
      const classified = classifyAppError(err);
      if (classified.isAbort) return;
      if (
        classified.isRestricted ||
        classified.isVersionUnavailable ||
        classified.status === 409
      ) {
        set({ ...unavailablePatch(classified), appKey: key });
        return;
      }
      set({
        status: "error",
        resolveErrorCode: classified.code ?? null,
        resolveErrorStatus: classified.status ?? null,
        resolveErrorMessage: classified.message || i18n.t("errors.networkError"),
      });
    }
  },

  retryResolve: async () => {
    const key = get().appKey;
    if (key) await get().selectApp(key);
  },

  clearToGeneral: () => {
    cancelRequests();
    set(emptyState());
  },

  send: async (rawQuestion) => {
    const question = rawQuestion.trim();
    const state = get();
    const { appKey, app, status, loading, restoring } = state;
    if (!question || !appKey || !app || status !== "ready" || loading || restoring) {
      return;
    }
    const { gen, signal } = beginRequest();
    const knownRunIds = new Set(
      state.messages.map((m) => m.runId).filter((id): id is string => Boolean(id)),
    );
    const userMessage: AiAppMessageView = {
      id: nextMessageId("u"),
      role: "user",
      content: question,
      question,
    };
    const placeholderId = nextMessageId("a");
    const placeholder: AiAppMessageView = {
      id: placeholderId,
      role: "assistant",
      content: "",
      question,
      isStreaming: true,
    };
    set((current) => ({
      messages: [...current.messages, userMessage, placeholder],
      loading: true,
      error: null,
      restoreErrorCode: null,
    }));

    let targetSessionId = state.sessionId;
    try {
      if (!targetSessionId) {
        const created = await createMyAiApplicationSession(appKey, { signal });
        if (gen !== appRequestGen) return;
        const currentApp = get().app ?? app;
        if (
          created.versionNo !== currentApp.versionNo ||
          created.manifestDigest !== currentApp.manifestDigest
        ) {
          set({
            app: {
              ...currentApp,
              versionNo: created.versionNo,
              manifestDigest: created.manifestDigest,
              hitType: created.hitType,
            },
            notice: i18n.t("aiApp.notice.versionChanged", {
              from: String(currentApp.versionNo),
              to: String(created.versionNo),
            }),
          });
        }
        targetSessionId = created.sessionId;
        set({ sessionId: created.sessionId, session: created });
      }
      const run = await queryMyAiApplication(
        appKey,
        {
          sessionId: targetSessionId,
          question,
          filters: {},
          parameters: {},
        },
        { signal },
      );
      if (gen !== appRequestGen) return;
      const latestApp = get().app ?? app;
      if (
        run.versionNo !== latestApp.versionNo ||
        run.manifestDigest !== latestApp.manifestDigest
      ) {
        set({
          app: {
            ...latestApp,
            versionNo: run.versionNo,
            manifestDigest: run.manifestDigest,
          },
          notice: i18n.t("aiApp.notice.versionChanged", {
            from: String(latestApp.versionNo),
            to: String(run.versionNo),
          }),
        });
      }
      const mapped = mapRunToAssistantFields(run);
      const assistant: AiAppMessageView = {
        ...placeholder,
        ...mapped,
        id: placeholderId,
        role: "assistant",
        content: mapped.content ?? "",
        question: run.question ?? question,
        sessionId: targetSessionId,
        isStreaming: false,
      };
      set((current) => ({
        messages: patchMessageById(current.messages, placeholderId, assistant),
        error: null,
      }));
      await fetchEvidenceOrThrow(gen, appKey, run.runId, signal, (citations, locator) => {
        set((current) => ({
          messages: patchMessageById(current.messages, placeholderId, {
            citations,
            evidenceLocator: locator,
          }),
        }));
      });
      if (gen !== appRequestGen) return;
      set({ loading: false });
    } catch (err) {
      if (gen !== appRequestGen) return;
      const classified = classifyAppError(err);
      if (classified.isAbort) return;
      if (
        classified.isRestricted ||
        classified.isVersionUnavailable ||
        classified.status === 409
      ) {
        set(unavailablePatch(classified));
        return;
      }
      const recovered = await recoverAmbiguousRun({
        gen,
        appKey,
        sessionId: targetSessionId,
        placeholderId,
        knownRunIds,
        signal,
        set,
      });
      if (gen !== appRequestGen) return;
      if (recovered) {
        set({ loading: false });
        return;
      }
      const errorText = classified.message || i18n.t("errors.networkError");
      set((current) => ({
        messages: patchMessageById(current.messages, placeholderId, {
          content: errorText,
          isError: true,
          isStreaming: false,
          errorMessage: errorText,
        }),
        loading: false,
        error: errorText,
      }));
    }
  },

  startNewSession: () => {
    cancelRequests();
    set({
      sessionId: null,
      session: null,
      messages: [],
      loading: false,
      error: null,
      notice: null,
      restoreErrorCode: null,
      restoring: false,
    });
  },

  loadHistory: async (options) => {
    const { appKey, status, historyLoading, historySessions } = get();
    if (!appKey || status !== "ready" || historyLoading) return;
    const gen = appRequestGen;
    const offset = options?.append ? historySessions.length : 0;
    set({ historyLoading: true, historyError: null });
    try {
      const res = await listMyAiApplicationSessions(appKey, {
        limit: HISTORY_PAGE_SIZE,
        offset,
      });
      if (gen !== appRequestGen || get().appKey !== appKey) return;
      const nextItems = options?.append
        ? [...get().historySessions, ...res.items]
        : res.items;
      set({
        historySessions: nextItems,
        historyTotal: res.total,
        historyLoading: false,
      });
    } catch (err) {
      if (gen !== appRequestGen || get().appKey !== appKey) return;
      const classified = classifyAppError(err);
      if (classified.isAbort) return;
      if (
        classified.isRestricted ||
        classified.isVersionUnavailable ||
        classified.status === 409
      ) {
        set(unavailablePatch(classified));
        return;
      }
      set({
        historyLoading: false,
        historyError: classified.message || i18n.t("errors.networkError"),
      });
    }
  },

  restoreSession: async (sessionId) => {
    const { appKey, app, status } = get();
    if (!appKey || !app || status !== "ready") return;
    const { gen, signal } = beginRequest();
    set({
      restoring: true,
      error: null,
      restoreErrorCode: null,
      notice: null,
      messages: [],
      session: null,
      sessionId: null,
      loading: false,
    });
    try {
      const restoredSession = await getMyAiApplicationSession(appKey, sessionId, {
        signal,
      });
      if (gen !== appRequestGen) return;
      const notice =
        restoredSession.versionNo !== app.versionNo
          ? i18n.t("aiApp.notice.restoredVersion", {
              version: String(restoredSession.versionNo),
            })
          : null;
      set({
        session: restoredSession,
        sessionId: restoredSession.sessionId,
        notice,
      });
      const runsIndex = await listMyAiApplicationRuns(
        appKey,
        sessionId,
        { limit: RESTORE_RUN_LIMIT, offset: 0 },
        { signal },
      );
      if (gen !== appRequestGen) return;
      const messages: AiAppMessageView[] = [];
      let lastAssistantId: string | null = null;
      let lastRunId: string | null = null;
      for (const item of runsIndex.items) {
        const run = await getMyAiApplicationRun(appKey, item.runId, { signal });
        if (gen !== appRequestGen) return;
        const pair = runToMessages(run, null, restoredSession.sessionId);
        messages.push(...pair);
        const assistant = pair[pair.length - 1];
        lastAssistantId = assistant.id;
        lastRunId = run.runId;
      }
      set({ messages });
      if (lastRunId && lastAssistantId) {
        const assistantId = lastAssistantId;
        await fetchEvidenceOrThrow(gen, appKey, lastRunId, signal, (citations, locator) => {
          set((current) => ({
            messages: patchMessageById(current.messages, assistantId, {
              citations,
              evidenceLocator: locator,
            }),
          }));
        });
      }
      if (gen !== appRequestGen) return;
      set({ restoring: false, error: null });
    } catch (err) {
      if (gen !== appRequestGen) return;
      const classified = classifyAppError(err);
      if (classified.isAbort) return;
      if (classified.isVersionUnavailable) {
        set({
          restoring: false,
          restoreErrorCode: classified.code ?? "VERSION_RETIRED",
          messages: [],
          sessionId: null,
          session: null,
          notice: null,
        });
        return;
      }
      if (classified.isRestricted || classified.status === 409) {
        set({
          ...unavailablePatch(classified),
          app: null,
          status: "unavailable",
        });
        return;
      }
      set({
        restoring: false,
        error: classified.message || i18n.t("errors.networkError"),
        messages: [],
        sessionId: null,
        session: null,
      });
    }
  },

  reset: () => {
    cancelRequests();
    set(emptyState());
  },
}));

interface RecoverArgs {
  gen: number;
  appKey: string;
  sessionId: string | null;
  placeholderId: string;
  knownRunIds: Set<string>;
  signal: AbortSignal;
  set: (
    partial:
      | Partial<AiAppChatState>
      | ((state: AiAppChatState) => Partial<AiAppChatState>),
  ) => void;
}

/** 查询结果不明：只按会话运行索引读取**新出现**的运行，不重复 POST。 */
async function recoverAmbiguousRun(args: RecoverArgs): Promise<boolean> {
  const { gen, appKey, sessionId, placeholderId, knownRunIds, signal, set } = args;
  if (!sessionId) return false;
  try {
    const index = await listMyAiApplicationRuns(
      appKey,
      sessionId,
      { limit: 20, offset: 0 },
      { signal },
    );
    if (gen !== appRequestGen) return false;
    const candidate: AiApplicationRunIndexItem | undefined = index.items
      .slice()
      .reverse()
      .find((item) => !knownRunIds.has(item.runId));
    if (!candidate) return false;
    const run = await getMyAiApplicationRun(appKey, candidate.runId, { signal });
    if (gen !== appRequestGen) return false;
    const mapped = mapRunToAssistantFields(run);
    set((current) => ({
      messages: patchMessageById(current.messages, placeholderId, {
        ...mapped,
        content: mapped.content ?? "",
        question: run.question ?? null,
        sessionId: args.sessionId,
        isStreaming: false,
        isError: mapped.isError ?? false,
      }),
      error: null,
    }));
    await fetchEvidenceOrThrow(gen, appKey, run.runId, signal, (citations, locator) => {
      set((current) => ({
        messages: patchMessageById(current.messages, placeholderId, {
          citations,
          evidenceLocator: locator,
        }),
      }));
    });
    return true;
  } catch {
    return false;
  }
}

onUserSwitch(() => {
  useAiAppChatStore.getState().reset();
});
