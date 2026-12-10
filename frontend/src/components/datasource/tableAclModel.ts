/** 表级权限面板的纯逻辑（无副作用，便于单测）。
 *
 * 归一口径与后端 `app/services/data_table_keys.py::normalizeTableName` 对齐：
 * 取最后一段（去 owner 前缀）→ 去外层引号 → 大写裸名。
 */
import type {
  DataPermissionGrantRead,
  PermissionSubjectType,
} from "../../api/dataPermission";

/** 授权主体下拉项。 */
export interface SubjectOption {
  value: number;
  label: string;
}

/** 某个主体在某数据源上的授权汇总。 */
export interface SubjectGrantSummary {
  subjectId: number;
  /** true ⇒ 该主体对该数据源全表授权（此时 tables 为空）。 */
  fullAccess: boolean;
  /** 表级授权的表名集合（归一后的大写裸名）。 */
  tables: string[];
}

const QUOTE_PAIRS: Readonly<Record<string, string>> = {
  '"': '"',
  "'": "'",
  "`": "`",
  "[": "]",
  "{": "}",
};

/** 去外层成对引号。 */
function stripQuotes(value: string): string {
  const first = value.charAt(0);
  const last = value.charAt(value.length - 1);
  if (value.length >= 2 && QUOTE_PAIRS[first] === last) {
    return value.slice(1, -1);
  }
  return value;
}

/** 表名归一：最后一段 → 去引号 → 大写；空值返回 null。 */
export function normalizeTableName(raw: string | null | undefined): string | null {
  if (!raw) {
    return null;
  }
  const lastSegment = raw.trim().split(".").pop() ?? "";
  const unquoted = stripQuotes(lastSegment).trim();
  return unquoted ? unquoted.toUpperCase() : null;
}

/** 把授权行按主体聚合（同一主体多行 ⇒ 一条汇总）。 */
export function summarizeGrants(
  rows: readonly DataPermissionGrantRead[],
): SubjectGrantSummary[] {
  const bySubject = new Map<number, SubjectGrantSummary>();
  for (const row of rows) {
    const current = bySubject.get(row.subjectId) ?? {
      subjectId: row.subjectId,
      fullAccess: false,
      tables: [],
    };
    const table = normalizeTableName(row.tableName);
    const tables =
      table && !current.tables.includes(table)
        ? [...current.tables, table]
        : current.tables;
    bySubject.set(row.subjectId, {
      ...current,
      fullAccess: current.fullAccess || row.fullAccess === true,
      tables,
    });
  }
  return [...bySubject.values()].sort((a, b) => a.subjectId - b.subjectId);
}

/** 按主体类型切分授权行。 */
export function rowsBySubjectType(
  rows: readonly DataPermissionGrantRead[],
  subjectType: PermissionSubjectType,
): DataPermissionGrantRead[] {
  return rows.filter((row) => row.subjectType === subjectType);
}

/** 主体 id → 展示名（未知主体回退为 `#id`）。 */
export function buildSubjectLabelMap(
  subjects: readonly SubjectOption[],
): Map<number, string> {
  return new Map(subjects.map((subject) => [subject.value, subject.label]));
}
