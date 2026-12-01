/** 作业指导书复核 API 客户端（批 2b-iii-b Task 6）。
 *
 * 端点（后端 `app/api/v1/workbook_review.py`，挂 `/api/v1/documents`）：
 * - `GET  /documents/{catalogId}/workbook/review`                        复核包（版式/问题/关系/证据）
 * - `POST /documents/{catalogId}/workbook/review/relations/{id}/decision` 关系决策（CONFIRM/REJECT + CAS）
 * - `POST /documents/{catalogId}/workbook/review/issues/{id}/resolve`     问题代码关闭（admin）
 * - `POST /documents/{catalogId}/workbook/reassign-template`              人工指定版式重跑关联（admin）
 *
 * 响应键为 camelCase（后端 `_relationToDict` / `_evidenceToDict` /
 * `_issueToDict` / `_templateInfo` 投影）；复核包是**裸对象**（无 success
 * 信封），故直接取 `res.data`。
 *
 * 写面端点一律 `silentErrors: true`：**错误文案由页面自己展示**
 * （复核页需要在页面上呈现后端文案 + 刷新复核包），避免与全局 toast 重复弹。
 */

import { httpClient } from "./client";

const BASE = "/documents";

// ---------------------------------------------------------------------------
// 类型（与后端序列化一一对应）
// ---------------------------------------------------------------------------

/** 版式识别状态：命中 / 低置信（并列）/ 未识别。 */
export type WorkbookTemplateStatus = "MATCHED" | "AMBIGUOUS" | "UNKNOWN";

/** 图文关系复核状态：候选 / 已确认 / 已拒绝。 */
export type WorkbookRelationReviewStatus =
  | "CANDIDATE"
  | "CONFIRMED"
  | "REJECTED";

/** 绘图证据确认状态：自动 / 已确认 / 已拒绝。 */
export type WorkbookEvidenceConfirmationStatus =
  | "AUTO"
  | "CONFIRMED"
  | "REJECTED";

/** 问题代码复核状态：待处理 / 已处理。 */
export type WorkbookIssueReviewStatus = "OPEN" | "RESOLVED";

/** 五类业务问题代码 + 版式未知标记（后端 `workbook_issue.issue_code`）。 */
export type WorkbookIssueCode =
  | "MISSING_FIELD"
  | "IMAGE_MISMATCH"
  | "PARAM_CONFLICT"
  | "POSSIBLE_MISSING_PAGE"
  | "DUPLICATE_PAGE"
  | "UNKNOWN_TEMPLATE";

/** 版式候选（识别打分结果；低置信时用于人工重选）。 */
export interface WorkbookTemplateCandidate {
  templateKey: string;
  templateName: string;
  score: number;
}

/** 命中版式详情（`template` 为 null 时表示未命中/低置信）。 */
export interface WorkbookTemplateInfo {
  templateKey: string;
  templateName: string;
  score: number;
  status: WorkbookTemplateStatus;
  candidates: WorkbookTemplateCandidate[];
}

/** 图文关系候选行（复核对象：图 ↔ 工步）。 */
export interface WorkbookRelationRow {
  id: number;
  versionId: number;
  parseRunId: number;
  /** 步骤块（`document_block.id`；工序级载体可空）。 */
  stepBlockId: number | null;
  /** 图号（图1..图8；按空间位置匹配时可空）。 */
  figureNo: string | null;
  /** 绘图证据（`graphic_evidence.id`）。 */
  evidenceId: number | null;
  /** 关联角色（照片/示意图/标注……）。 */
  role: string | null;
  /** 匹配依据（空间位置/标签/图号）。 */
  matchBasis: string | null;
  reviewStatus: WorkbookRelationReviewStatus;
  /** 乐观版本号（CAS 令牌；决策时回传）。 */
  revision: number;
  updatedAt: string | null;
}

/** 绘图证据行（左栏：绘图对象 + 位置）。 */
export interface WorkbookEvidenceRow {
  id: number;
  versionId: number;
  parseRunId: number;
  sheetName: string;
  /** 锚点单元格区间（如 D8:E12）。 */
  cellRange: string;
  objectId: string;
  anchorType: string;
  pageCoords: Record<string, unknown> | null;
  objectRole: string | null;
  /** 图形文字 / OCR 文本。 */
  extractedText: string | null;
  mediaKey: string | null;
  previewKey: string | null;
  sourceType: string;
  confirmationStatus: WorkbookEvidenceConfirmationStatus;
  mediaSha256: string | null;
  mediaSize: number | null;
}

/** 问题代码行（`detail` 为 JSONB，可空）。 */
export interface WorkbookIssueRow {
  id: number;
  versionId: number;
  parseRunId: number;
  /** 关联的问题块（run 级问题为空）。 */
  blockId: number | null;
  issueCode: WorkbookIssueCode;
  detail: Record<string, unknown> | null;
  reviewStatus: WorkbookIssueReviewStatus;
  updatedAt: string | null;
}

/** 复核包（GET bundle）。 */
export interface WorkbookReviewBundle {
  /** 命中版式；未命中/低置信时为 null（此时看 `templateStatus`）。 */
  template: WorkbookTemplateInfo | null;
  templateStatus: WorkbookTemplateStatus;
  /** 版式候选打分（人工重选下拉用）。 */
  templateCandidates: WorkbookTemplateCandidate[];
  issues: WorkbookIssueRow[];
  relations: WorkbookRelationRow[];
  evidence: WorkbookEvidenceRow[];
}

/** 关系决策请求体（`expectedRevision` 携带即触发后端 CAS）。 */
export interface WorkbookDecisionBody {
  action: "CONFIRM" | "REJECT";
  expectedRevision?: number;
}

/** 模板重选回执（后端 `reassignTemplate`）。 */
export interface WorkbookReassignResult {
  status: string;
  templateKey: string;
  steps: number;
  inspections: number;
  relations: number;
  issues: number;
}

// ---------------------------------------------------------------------------
// 端点
// ---------------------------------------------------------------------------

/** 复核包：当前发布版本最新 READY run 的版式 + 问题 + 关系 + 证据。 */
export async function listWorkbookReview(
  catalogId: number,
): Promise<WorkbookReviewBundle> {
  const res = await httpClient.get<WorkbookReviewBundle>(
    `${BASE}/${catalogId}/workbook/review`,
    { silentErrors: true },
  );
  return res.data;
}

/** 关系决策（CONFIRM/REJECT）；携带 `expectedRevision` 时后端做 CAS，冲突 ⇒ 409。 */
export async function decideRelation(
  catalogId: number,
  relationId: number,
  body: WorkbookDecisionBody,
): Promise<WorkbookRelationRow> {
  const res = await httpClient.post<WorkbookRelationRow>(
    `${BASE}/${catalogId}/workbook/review/relations/${relationId}/decision`,
    body,
    { silentErrors: true },
  );
  return res.data;
}

/** 关闭问题代码（OPEN → RESOLVED，admin-only）。 */
export async function resolveIssue(
  catalogId: number,
  issueId: number,
): Promise<WorkbookIssueRow> {
  const res = await httpClient.post<WorkbookIssueRow>(
    `${BASE}/${catalogId}/workbook/review/issues/${issueId}/resolve`,
    {},
    { silentErrors: true },
  );
  return res.data;
}

/** 人工指定版式并重跑关联（清旧 CANDIDATE，保留 CONFIRMED/REJECTED，admin-only）。 */
export async function reassignTemplate(
  catalogId: number,
  templateKey: string,
): Promise<WorkbookReassignResult> {
  const res = await httpClient.post<WorkbookReassignResult>(
    `${BASE}/${catalogId}/workbook/reassign-template`,
    { templateKey },
    { silentErrors: true },
  );
  return res.data;
}
