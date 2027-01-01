/** audit_log 类型定义（Phase 4.5 治理 API）。

对齐后端 AuditLogRead（Pydantic CamelModel → 前端 camelCase）。
*/

export interface AuditLog {
  id: number;
  entityType: string;
  /** 后端 DB 列可空（如 research_checkpoint 记事件无整数主键）⇒ 允许 null。 */
  entityId: number | null;
  action: string;
  actor: string;
  actorDepartments: string | null;
  beforeJson: Record<string, unknown> | null;
  afterJson: Record<string, unknown> | null;
  createdAt: string; // ISO datetime string
}

export interface AuditLogPage {
  rows: AuditLog[];
  total: number;
}

export interface AuditLogFilters {
  entityType?: string;
  entityId?: string;
  actor?: string;
  since?: string; // ISO date string YYYY-MM-DD
  until?: string; // ISO date string YYYY-MM-DD
  limit?: number;
  offset?: number;
  actorDepartments?: string;
  action?: string;
}
