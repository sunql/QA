"""运行看板聚合 SQL（批 5c）——与 `ops_dashboard_service` 分离以控制文件体量。

只读 SQL 片段：窗口参数统一为 ``:since``（含）/``:until``（不含）的 UTC 半开区间。
口径见设计稿「指标口径」；本模块不含任何业务函数，便于单测/复用。
"""

from __future__ import annotations

#: 索引耗时排除码（代码内拼写照录，见 document_index_publish_service）。
INDEX_STALE_ERROR_CODE = "INDEX_RUN_STALE_SUCCEDDED"


def _msBetween(endColumn: str, startColumn: str) -> str:
    """毫秒差 SQL 表达式（负值夹到 0，四舍五入为 BIGINT）。"""
    return f"CAST(ROUND(GREATEST(EXTRACT(EPOCH FROM ({endColumn} - {startColumn})), 0) * 1000) AS BIGINT)"


QUEUE_SQL = """
SELECT stage, kind, state, count(*) AS count,
       min(created_time) FILTER (WHERE state = 'QUEUED') AS oldest_queued
FROM document_processing_job
WHERE state IN ('QUEUED', 'LEASED', 'RUNNING')
GROUP BY stage, kind, state
"""

JOB_TIMING_SQL = f"""
SELECT stage, kind,
       CASE WHEN first_started_at IS NOT NULL
            THEN {_msBetween("first_started_at", "created_time")} END AS queue_wait_ms,
       CASE WHEN attempt_started_at IS NOT NULL
            THEN {_msBetween("finished_at", "attempt_started_at")} END AS job_total_ms,
       {_msBetween("finished_at", "created_time")} AS end_to_end_ms,
       first_started_at IS NULL AS missing_first_start
FROM document_processing_job
WHERE state IN ('SUCCEEDED', 'FAILED')
  AND finished_at >= :since AND finished_at < :until
"""

PARSE_TIMING_SQL = f"""
SELECT {_msBetween("pr.created_time", "j.attempt_started_at")} AS ms
FROM document_processing_job j
JOIN document_catalog c ON c.id = j.catalog_id
JOIN LATERAL (
    SELECT p.created_time
    FROM document_parse_run p
    WHERE p.version_id = c.published_version_id
      AND p.created_time >= j.attempt_started_at
    ORDER BY p.created_time ASC
    LIMIT 1
) pr ON true
WHERE j.state = 'SUCCEEDED' AND j.kind = 'FULL'
  AND j.finished_at >= :since AND j.finished_at < :until
  AND j.attempt_started_at IS NOT NULL
  AND c.published_version_id IS NOT NULL
"""

INDEX_TIMING_SQL = f"""
SELECT {_msBetween("updated_time", "created_time")} AS ms
FROM document_index_run
WHERE state IN ('WRITTEN', 'VERIFIED', 'FAILED')
  AND (error_code IS NULL OR error_code <> '{INDEX_STALE_ERROR_CODE}')
  AND created_time >= :since AND created_time < :until
"""

FAILURE_BY_STAGE_SQL = """
SELECT stage, kind,
       count(*) FILTER (WHERE state = 'SUCCEEDED') AS succeeded,
       count(*) FILTER (WHERE state = 'FAILED') AS failed
FROM document_processing_job
WHERE state IN ('SUCCEEDED', 'FAILED')
  AND finished_at >= :since AND finished_at < :until
GROUP BY stage, kind
"""

FAILURE_BY_CODE_SQL = """
SELECT stage, COALESCE(error_code, 'UNKNOWN') AS error_code, count(*) AS count
FROM document_processing_job
WHERE state = 'FAILED'
  AND finished_at >= :since AND finished_at < :until
GROUP BY stage, COALESCE(error_code, 'UNKNOWN')
"""

PARSE_RUN_ERRORS_SQL = """
SELECT COALESCE(error_code, 'UNKNOWN') AS error_code, count(*) AS count
FROM document_parse_run
WHERE quality_status = 'FAILED'
  AND created_time >= :since AND created_time < :until
GROUP BY COALESCE(error_code, 'UNKNOWN')
"""

INDEX_RUN_ERRORS_SQL = """
SELECT COALESCE(error_code, 'UNKNOWN') AS error_code, count(*) AS count
FROM document_index_run
WHERE state = 'FAILED'
  AND created_time >= :since AND created_time < :until
GROUP BY COALESCE(error_code, 'UNKNOWN')
"""

#: 当前发布 parse run 的解析（三块复核共用）：
#: catalog.published_index_run_id → index_run.parse_run_id；为 NULL（哨兵/无 v2
#: 批次）⇒ 该版本最新 READY parse run。
#: 圈定条件：catalog.status='ACTIVE' 且 published_version_id 非空。
REVIEW_CTE = """
WITH active_catalog AS (
    SELECT c.id AS catalog_id,
           c.published_version_id AS version_id,
           ir.parse_run_id AS run_id
    FROM document_catalog c
    LEFT JOIN document_index_run ir ON ir.id = c.published_index_run_id
    WHERE c.status = 'ACTIVE' AND c.published_version_id IS NOT NULL
),
resolved AS (
    SELECT cc.catalog_id, cc.run_id
    FROM active_catalog cc
    WHERE cc.run_id IS NOT NULL
    UNION ALL
    SELECT cc.catalog_id, pr.id AS run_id
    FROM active_catalog cc
    JOIN LATERAL (
        SELECT p.id
        FROM document_parse_run p
        WHERE p.version_id = cc.version_id AND p.quality_status = 'READY'
        ORDER BY p.run_no DESC
        LIMIT 1
    ) pr ON true
    WHERE cc.run_id IS NULL
)
"""

BLOCK_REVIEW_SQL = (
    REVIEW_CTE
    + """
SELECT b.review_status, count(*) AS count
FROM resolved r
JOIN document_block b ON b.parse_run_id = r.run_id
WHERE b.is_boilerplate = false AND b.block_type <> 'table_row'
GROUP BY b.review_status
"""
)

CLAUSE_REVIEW_SQL = (
    REVIEW_CTE
    + """
SELECT cc.status, count(*) AS count
FROM active_catalog c
JOIN contract_clause_candidate cc ON cc.version_id = c.version_id
GROUP BY cc.status
"""
)

GRAPHIC_RELATION_REVIEW_SQL = (
    REVIEW_CTE
    + """
SELECT gr.review_status, count(*) AS count
FROM resolved r
JOIN graphic_relation gr ON gr.parse_run_id = r.run_id
GROUP BY gr.review_status
"""
)

GRAPHIC_EVIDENCE_REVIEW_SQL = (
    REVIEW_CTE
    + """
SELECT ge.confirmation_status, count(*) AS count
FROM resolved r
JOIN graphic_evidence ge ON ge.parse_run_id = r.run_id
WHERE EXISTS (
        SELECT 1 FROM graphic_relation gr WHERE gr.parse_run_id = ge.parse_run_id
    )
   OR EXISTS (
        SELECT 1 FROM workbook_issue wi WHERE wi.parse_run_id = ge.parse_run_id
    )
GROUP BY ge.confirmation_status
"""
)

WORKBOOK_ISSUE_REVIEW_SQL = (
    REVIEW_CTE
    + """
SELECT wi.review_status, count(*) AS count
FROM resolved r
JOIN workbook_issue wi ON wi.parse_run_id = r.run_id
GROUP BY wi.review_status
"""
)

NO_PUBLISHED_PARSE_RUN_SQL = (
    REVIEW_CTE
    + """
SELECT count(*) AS count
FROM active_catalog cc
WHERE NOT EXISTS (SELECT 1 FROM resolved r WHERE r.catalog_id = cc.catalog_id)
"""
)

EVIDENCE_DOCUMENTS_SQL = """
SELECT
    count(*) FILTER (
        WHERE c.document_type = 'CONTRACT' AND c.ai_context_enabled
          AND c.published_version_id IS NOT NULL
    ) AS applicable,
    count(*) FILTER (
        WHERE c.document_type = 'CONTRACT' AND c.ai_context_enabled
          AND c.published_version_id IS NOT NULL
          AND EXISTS (
              SELECT 1 FROM contract_clause_candidate cc
              WHERE cc.version_id = c.published_version_id
                AND cc.status = 'ACCEPTED'
          )
    ) AS with_accepted,
    count(*) FILTER (
        WHERE c.ai_context_enabled AND c.published_index_run_id IS NOT NULL
    ) AS ai_ready,
    count(*) FILTER (
        WHERE c.document_type = 'CONTRACT' AND c.ai_context_enabled
          AND c.published_version_id IS NOT NULL
          AND NOT EXISTS (
              SELECT 1 FROM contract_clause_candidate cc
              WHERE cc.version_id = c.published_version_id
          )
    ) AS without_candidates
FROM document_catalog c
WHERE c.status = 'ACTIVE'
"""

EVIDENCE_CLAUSES_SQL = """
SELECT
    count(*) FILTER (WHERE cc.status = 'ACCEPTED') AS accepted,
    count(*) FILTER (WHERE cc.status IN ('ACCEPTED', 'REJECTED', 'MERGED'))
        AS reviewed
FROM document_catalog c
JOIN contract_clause_candidate cc ON cc.version_id = c.published_version_id
WHERE c.status = 'ACTIVE' AND c.document_type = 'CONTRACT'
  AND c.ai_context_enabled AND c.published_version_id IS NOT NULL
"""

RECALL_BASE_SQL = """
SELECT id, run_at, golden_version, git_sha, case_count, corpus_doc_count,
       metrics, passed, engine
FROM retrieval_eval_run
WHERE {enginePredicate}
ORDER BY run_at DESC, id DESC
LIMIT 1
"""
