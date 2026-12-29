-- V1.0 A01 · 隔离演示合成数据种子（仅 qa_metadata_test_a01 测试库）
--
-- ⛔ 禁止对 5433 qa_metadata（生产/共享）执行；脚本内置库名守卫。
-- 用途：为 1440×900 样板页复核补充两张合成业务对象：
--   · A01PUB  已发布（权威发布指针 → 卡片真实「已发布」绿标）
--   · A01LONG 长名 + 附域（质量域/物流域）+ 真实责任人
-- 依赖：D01 身份矩阵已创建 d01_org_proc / d01_buyer_proc。
-- 执行后必须重启后端（businessObjectRegistry warmUp 只在 lifespan）。

BEGIN;

DO $$
BEGIN
  IF current_database() <> 'qa_metadata_test_a01' THEN
    RAISE EXCEPTION 'A01 种子只允许在测试库 qa_metadata_test_a01 执行，当前库=%', current_database();
  END IF;
END
$$;

INSERT INTO ontology_class (
  class_name, source_table, object_type, created_by,
  responsible_department, responsible_user,
  created_time, updated_time, version, valid_from
)
SELECT 'A01 已发布演示头类', 'public.a01_pub_object', 'Master', 'admin',
  'd01_org_proc', 'd01_buyer_proc',
  now(), now(), 1, now()
WHERE NOT EXISTS (
  SELECT 1 FROM ontology_class c WHERE c.class_name = 'A01 已发布演示头类'
);

INSERT INTO ontology_class (
  class_name, source_table, object_type, created_by,
  responsible_department, responsible_user,
  created_time, updated_time, version, valid_from
)
SELECT 'A01 长名多域演示头类', 'public.a01_long_object', 'Master', 'admin',
  'd01_org_proc', 'd01_buyer_proc',
  now(), now(), 1, now()
WHERE NOT EXISTS (
  SELECT 1 FROM ontology_class c WHERE c.class_name = 'A01 长名多域演示头类'
);

INSERT INTO semantic_release (
  domain_code, version, status, schema_version,
  manifest_json, manifest_hash, created_by, activated_time, note,
  created_time, updated_time
)
SELECT NULL, 'a01-demo-pub-1', 'ACTIVE', 'v2',
  '{"businessObjects":[{"code":"A01PUB"}],"generatedBy":"V10-A01"}'::jsonb,
  '25a0a46154f3831c141db0f15cf1c52c32e4273079c15688855ed8919aa7251f',
  'admin', now(),
  'V1.0 A01 合成演示发布（仅测试库；权威指针写入已发布对象）',
  now(), now()
WHERE NOT EXISTS (
  SELECT 1 FROM semantic_release r WHERE r.version = 'a01-demo-pub-1'
);

INSERT INTO business_object (
  code, name, header_class_id, graph_label, primary_domain_id,
  published_release_id, description, created_by, created_time, updated_time
)
SELECT 'A01PUB', '已发布演示业务对象', c.id, c.class_name, 'PROCUREMENT',
  r.id,
  'V1.0 A01 合成已发布对象（权威发布指针 ⇒ 真实已发布绿标）',
  'admin', now(), now()
FROM ontology_class c, semantic_release r
WHERE c.class_name = 'A01 已发布演示头类'
  AND r.version = 'a01-demo-pub-1'
  AND NOT EXISTS (SELECT 1 FROM business_object b WHERE b.code = 'A01PUB');

INSERT INTO business_object (
  code, name, header_class_id, graph_label, primary_domain_id,
  description, created_by, created_time, updated_time
)
SELECT 'A01LONG', '供应商准入与年度寻源策略协同管理业务对象（含全生命周期）',
  c.id, c.class_name, 'PROCUREMENT',
  'V1.0 A01 合成长名与多域演示对象（主域采购域 + 附域质量域/物流域）',
  'admin', now(), now()
FROM ontology_class c
WHERE c.class_name = 'A01 长名多域演示头类'
  AND NOT EXISTS (SELECT 1 FROM business_object b WHERE b.code = 'A01LONG');

INSERT INTO business_object_domain (bo_code, domain_id)
SELECT 'A01LONG', 'QUALITY'
WHERE NOT EXISTS (
  SELECT 1 FROM business_object_domain d WHERE d.bo_code = 'A01LONG' AND d.domain_id = 'QUALITY'
);

INSERT INTO business_object_domain (bo_code, domain_id)
SELECT 'A01LONG', 'LOGISTICS'
WHERE NOT EXISTS (
  SELECT 1 FROM business_object_domain d WHERE d.bo_code = 'A01LONG' AND d.domain_id = 'LOGISTICS'
);

COMMIT;
