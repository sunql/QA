-- C01 · 隔离实测数据种子（仅 qa_metadata_test_c01 @ 5434；⛔ 禁止对 5433/生产执行）
--
-- 用途：业务对象卡片/列表「责任矩阵 × 发布状态」真实数据覆盖：
--   C01BOTH     部门+责任人 / 已发布(ACTIVE)      / Master
--   C01DEPT     仅部门         / 无指针(待维护)   / Transaction
--   C01USER     仅责任人       / 已归档(ARCHIVED) / Transaction
--   C01NONE     都缺           / 无指针(待维护)   / Reference（超长名称 + 长描述）
--   C01GHOST    标识存在但无实体显示名 / 草稿(DRAFT) / Event
--   C01CUSTOM   部门+责任人    / VALIDATED(PENDING→待维护) / 无对象类型（自定义英文数据）
--   C01UNBOUND  未绑头表类（待完善；责任与状态均缺）
--   C01MATERIAL 仅部门（物料类型图标样例） / Master
--
-- 前提：数据库已 alembic upgrade head（0234）；后端启动 seed 已创建 admin/roles/menu。
-- 口令不写进本文件：admin / c01_viewer 的 password_hash 由环境变量注入后单独设置
-- （见 verification.md §环境）。

\set ON_ERROR_STOP on
BEGIN;

DO $$
BEGIN
  IF current_database() <> 'qa_metadata_test_c01' THEN
    RAISE EXCEPTION 'refusing to seed: current_database=% (expected qa_metadata_test_c01)', current_database();
  END IF;
END $$;

-- 责任归属实体（组织 / 用户显示名）
INSERT INTO organizations (code, name, sort_order) VALUES
  ('d01_org_proc', 'D01 采购部', 1),
  ('d01_org_legal', 'D01 法务部', 2),
  ('d01_org_plain', 'D01 普通业务组', 3)
ON CONFLICT (code) DO NOTHING;

INSERT INTO users (username, display_name, enabled, must_change_password, password_hash) VALUES
  ('d01_buyer_proc', 'D01 采购角色', true, false, NULL),
  ('d01_legal_proc', 'D01 法务角色', true, false, NULL),
  ('d01_user_plain', 'D01 普通角色', true, false, NULL),
  ('c01_viewer', 'C01 只读身份', true, false, NULL)
ON CONFLICT (username) DO NOTHING;

-- 只读角色（非 admin ⇒ 服务端 403 / 列表过滤）
INSERT INTO roles (code, name, description) VALUES
  ('c01_readonly', 'C01 只读角色', '非 admin 只读身份（越权反例）')
ON CONFLICT (code) DO NOTHING;

INSERT INTO user_roles (user_id, role_id)
SELECT u.id, r.id FROM users u, roles r
WHERE u.username = 'c01_viewer' AND r.code = 'c01_readonly'
ON CONFLICT DO NOTHING;

-- 语义发布（全局范围；版本互异；manifest 不被读侧解析，仅满足 schema 约束）
INSERT INTO semantic_release (domain_code, version, status, schema_version, manifest_json, manifest_hash, created_by, created_time, updated_time)
VALUES
  (NULL, 'c01-release-active',    'ACTIVE',    'v2', '{"businessObjects":[{"code":"C01BOTH"}]}'::jsonb, repeat('a', 64), 'c01-evidence', now(), now()),
  (NULL, 'c01-release-archived',  'ARCHIVED',  'v2', '{"businessObjects":[{"code":"C01USER"}]}'::jsonb, repeat('b', 64), 'c01-evidence', now(), now()),
  (NULL, 'c01-release-draft',     'DRAFT',     'v2', '{"businessObjects":[{"code":"C01GHOST"}]}'::jsonb, repeat('c', 64), 'c01-evidence', now(), now()),
  (NULL, 'c01-release-validated', 'VALIDATED', 'v2', '{"businessObjects":[{"code":"C01CUSTOM"}]}'::jsonb, repeat('d', 64), 'c01-evidence', now(), now());

-- 头表类（责任元数据挂在头表类上，口径同 B01 契约）
INSERT INTO ontology_class (class_name, class_alias, description, source_table, created_by, created_time, updated_time, version, valid_from, object_type, responsible_department, responsible_user)
VALUES
  ('C01_Supplier',      '供应商', 'C01 责任全有样例',       'public.c01_supplier',       'c01-evidence', now(), now(), 1, now(), 'Master',      'd01_org_proc',  'd01_buyer_proc'),
  ('C01_PurchaseOrder', '采购订单', 'C01 仅部门样例',       'public.c01_purchase_order', 'c01-evidence', now(), now(), 1, now(), 'Transaction', 'd01_org_legal', NULL),
  ('C01_Receipt',       '到货单', 'C01 仅责任人样例',       'public.c01_receipt',        'c01-evidence', now(), now(), 1, now(), 'Transaction', NULL,            'd01_legal_proc'),
  ('C01_WorkOrder',     '生产工单', 'C01 都缺样例',         'public.c01_work_order',     'c01-evidence', now(), now(), 1, now(), 'Reference',   NULL,            NULL),
  ('C01_Ghost',         '幽灵责任', 'C01 标识无实体样例',   'public.c01_ghost',          'c01-evidence', now(), now(), 1, now(), 'Event',       'ghost_dept',    'ghost_user'),
  ('C01_Custom',        NULL,       'C01 自定义英文/无类型', 'public.c01_custom',         'c01-evidence', now(), now(), 1, now(), NULL,          'd01_org_plain', 'd01_user_plain'),
  ('C01_Material',      '物料', 'C01 物料类型图标样例', 'public.c01_material', 'c01-evidence', now(), now(), 1, now(), 'Master', 'd01_org_proc', NULL);

-- 业务对象
INSERT INTO business_object (code, name, header_class_id, graph_label, description, primary_domain_id, published_release_id, created_by, created_time, updated_time)
SELECT 'C01BOTH', '供应商', (SELECT id FROM ontology_class WHERE class_name='C01_Supplier'), 'C01_Supplier',
       '同时维护责任部门与责任人；真实已发布（ACTIVE 发布指针）', 'PROCUREMENT',
       (SELECT id FROM semantic_release WHERE version='c01-release-active'), 'c01-evidence', now(), now();
INSERT INTO business_object (code, name, header_class_id, graph_label, description, primary_domain_id, published_release_id, created_by, created_time, updated_time)
SELECT 'C01DEPT', '采购订单', (SELECT id FROM ontology_class WHERE class_name='C01_PurchaseOrder'), 'C01_PurchaseOrder',
       '仅维护责任部门；无发布指针（待维护）', 'PROCUREMENT', NULL, 'c01-evidence', now(), now();
INSERT INTO business_object (code, name, header_class_id, graph_label, description, primary_domain_id, published_release_id, created_by, created_time, updated_time)
SELECT 'C01USER', '到货单', (SELECT id FROM ontology_class WHERE class_name='C01_Receipt'), 'C01_Receipt',
       '仅维护责任人；指针指向已归档发布', 'LOGISTICS',
       (SELECT id FROM semantic_release WHERE version='c01-release-archived'), 'c01-evidence', now(), now();
INSERT INTO business_object (code, name, header_class_id, graph_label, description, primary_domain_id, published_release_id, created_by, created_time, updated_time)
SELECT 'C01NONE', '供应链协同与年度寻源策略全生命周期管理业务对象样例（超长名称用于省略与悬停验证）',
       (SELECT id FROM ontology_class WHERE class_name='C01_WorkOrder'), 'C01_WorkOrder',
       repeat('超长描述文本用于验证两行省略与可聚焦提示。', 8), 'QUALITY', NULL, 'c01-evidence', now(), now();
INSERT INTO business_object (code, name, header_class_id, graph_label, description, primary_domain_id, published_release_id, created_by, created_time, updated_time)
SELECT 'C01GHOST', '幽灵责任对象', (SELECT id FROM ontology_class WHERE class_name='C01_Ghost'), 'C01_Ghost',
       '责任标识不在组织/用户表 ⇒ 显示名为空，不得伪造人名', 'PROCUREMENT',
       (SELECT id FROM semantic_release WHERE version='c01-release-draft'), 'c01-evidence', now(), now();
INSERT INTO business_object (code, name, header_class_id, graph_label, description, primary_domain_id, published_release_id, created_by, created_time, updated_time)
SELECT 'C01CUSTOM', 'Custom English Object', (SELECT id FROM ontology_class WHERE class_name='C01_Custom'), NULL,
       'Custom English description retained as-is', 'PROCUREMENT',
       (SELECT id FROM semantic_release WHERE version='c01-release-validated'), 'c01-evidence', now(), now();
INSERT INTO business_object (code, name, header_class_id, graph_label, description, primary_domain_id, published_release_id, created_by, created_time, updated_time)
SELECT 'C01UNBOUND', '未绑本体类对象', NULL, NULL,
       '未绑头表类样例（待完善；责任与状态均缺）', 'QUALITY', NULL, 'c01-evidence', now(), now();
INSERT INTO business_object (code, name, header_class_id, graph_label, description, primary_domain_id, published_release_id, created_by, created_time, updated_time)
SELECT 'C01MATERIAL', '物料', (SELECT id FROM ontology_class WHERE class_name='C01_Material'), 'C01_Material',
       '物料主数据（Material 类型图标样例）', 'PROCUREMENT', NULL, 'c01-evidence', now(), now();

-- 附域（多域样例）
INSERT INTO business_object_domain (bo_code, domain_id) VALUES
  ('C01DEPT', 'LOGISTICS'),
  ('C01DEPT', 'QUALITY'),
  ('C01NONE', 'PROCUREMENT');

COMMIT;
