/** 文档目录行 → 作业指导书复核页的入口（批 2b-iii-b Task 6）。
 *
 * 复核对象是**单个文档**（catalogId）⇒ 走 URL 深链 `/documents/workbook-review/{catalogId}`，
 * 而不是抽屉：复核包要能分享 / 刷新复现。
 *
 * 入口可见性：作业指导书解析档位（`parseProfile=WORK_INSTRUCTION`）只对
 * **Excel**（xlsx/xls）生效，后端对其它档位（DOCX 等）不跑关联
 * （见 `app/services/workbook_association.py`）。前端拿不到 parseProfile，
 * 故按 mimeType 近似：Excel 家族或 MIME 未知（null / octet-stream，可能是
 * API 侧上传的 xlsx）时展示入口；其余（PDF / Word / 图片…）不展示。
 *
 * ⚠️ 跳转需要 Router 上下文，而 DocumentsPage 的既有单测是**裸渲染**（无
 * MemoryRouter）⇒ 这里先用 `useInRouterContext()` 判定，无 Router 时降级为
 * 不可点的占位（不抛错，既有测试保持绿）。真正的跳转在子组件里做
 * （`useNavigate` 只能在 Router 内调用）。
 */

import { Button } from "antd";
import { useInRouterContext, useNavigate } from "react-router-dom";
import { useTranslation } from "../../i18n";

export interface WorkInstructionReviewEntryProps {
  catalogId: number;
  /** 文档 MIME（`DocumentRead.mimeType`；null = 未知）。 */
  mimeType?: string | null;
}

/** 复核页路由（与 App.tsx 的 Route path 保持一致）。 */
export const WORKBOOK_REVIEW_ROUTE = "/documents/workbook-review";

/** MIME 未知时的兜底（MIME 未知可能是 API 侧上传的 xlsx）。 */
const UNKNOWN_MIME_TYPES = new Set(["", "application/octet-stream"]);

/** 该文档是否可能有作业指导书解析产物（Excel 家族 / MIME 未知）。 */
export function mayHaveWorkInstructionRun(mimeType?: string | null): boolean {
  if (!mimeType) return true;
  const normalized = mimeType.trim().toLowerCase();
  if (UNKNOWN_MIME_TYPES.has(normalized)) return true;
  return (
    normalized.includes("excel") ||
    normalized.includes("spreadsheet") ||
    normalized.includes("ms-excel")
  );
}

function NavigateToReview({ catalogId }: { catalogId: number }) {
  const navigate = useNavigate();
  const { t } = useTranslation();
  return (
    <Button
      size="small"
      onClick={() => navigate(`${WORKBOOK_REVIEW_ROUTE}/${catalogId}`)}
    >
      {t("document.workbookReview")}
    </Button>
  );
}

export default function WorkInstructionReviewEntry({
  catalogId,
  mimeType,
}: WorkInstructionReviewEntryProps) {
  const inRouter = useInRouterContext();
  const { t } = useTranslation();
  if (!mayHaveWorkInstructionRun(mimeType)) return null;
  if (!inRouter) {
    return (
      <Button size="small" disabled>
        {t("document.workbookReview")}
      </Button>
    );
  }
  return <NavigateToReview catalogId={catalogId} />;
}
