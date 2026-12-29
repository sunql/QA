-- UI-V15-A · V1.3「改前 V31」实拍的**合成只读身份 + 合成演示数据**种子。
--
-- 目标库：postgresql://qa_user@localhost:5434/qa_metadata_test_ui06（**仅测试库**）
--   ⛔ 禁止对 5433 `qa_metadata`（生产/共享元数据库）执行本脚本。
-- 用途：为「只读」验收场景提供一个**真实的非维护者身份**（角色不含 admin ⇒
--       前端 canMaintain=false ⇒ 页面出现真实只读提示条），
--       并让该身份能看见**一个真实业务对象**（走资产授权链，非 mock、非伪造 UI 状态）。
-- 内容全部为合成数据，不含任何真实客户数据。
--
-- 口径依据（源码）：
--   · 前端 canMaintain：frontend/src/pages/BusinessObjectPage.tsx:91（roles 含 admin）
--   · 导航叶码授权：backend/app/services/menu_visibility.py（ROLE/USER/ORG 并集）
--   · 目录可见范围：backend/app/services/business_object_scope.py
--       （可查询 = 头类 source_table → 资产键 ∈ 有效授权；可维护 = admin）
--   · 资产目录来源：backend/app/services/data_asset_catalog.py（schema_cache 行）
--   · 全表授权：asset_key IS NULL ⇒ fullAccess（data_permission_asset_service.py）
--
-- 执行方式（口令只走环境变量，不入库）：
--   PGPASSWORD=*** psql -h localhost -p 5434 -U qa_user -d qa_metadata_test_ui06 \
--     -v viewer_hash='<bcrypt>' -f docs/nav/evidence/UI-V15-A-before-seed.sql

BEGIN;

-- 1) 角色：非 admin ⇒ 只读（前端不给维护入口，服务端也拒绝写）。
INSERT INTO roles (code, name, description, created_time, updated_time)
VALUES (
  'v13_viewer', 'V13 只读演示角色',
  'UI-V15-A 只读场景合成角色（不含 admin ⇒ 无维护权）',
  now(), now()
)
ON CONFLICT (code) DO NOTHING;

-- 2) 合成只读用户（口令哈希由调用方用 :'viewer_hash' 传入，脚本内不含明文）。
INSERT INTO users (
  username, display_name, email, enabled,
  password_hash, must_change_password, created_time, updated_time
)
VALUES (
  'v13viewer', 'V13 只读演示用户', NULL, true,
  :'viewer_hash', false, now(), now()
)
ON CONFLICT (username) DO NOTHING;

-- 3) 用户 ⇒ 角色。
INSERT INTO user_roles (user_id, role_id)
SELECT u.id, r.id
FROM users u, roles r
WHERE u.username = 'v13viewer' AND r.code = 'v13_viewer'
ON CONFLICT DO NOTHING;

-- 4) 菜单叶码授权：只给「业务对象管理」一个叶码（二级栏仅此一项可见）。
INSERT INTO permission_grant (subject_type, subject_id, menu_code, created_time, updated_time)
SELECT 'ROLE', r.id, 'item.businessObjects', now(), now()
FROM roles r
WHERE r.code = 'v13_viewer'
ON CONFLICT (menu_code, subject_type, subject_id) DO NOTHING;

-- 5) 合成数据源（资产目录的宿主；仅测试库自指，不含真实连接凭据）。
INSERT INTO data_source (
  name, type, host, port, database_name, username, password_encrypted,
  description, is_active, is_default, created_by, created_time, updated_time
)
VALUES (
  'V13 只读演示数据源', 'postgresql', 'localhost', 5434,
  'qa_metadata_test_ui06', 'qa_user', 'synthetic-not-used',
  'UI-V15-A 只读场景合成数据源（仅测试库自指）',
  true, false, 'admin', now(), now()
)
ON CONFLICT DO NOTHING;

-- 6) 该数据源的资产目录（schema_cache 是仓内唯一的「有哪些物理对象」事实源）。
INSERT INTO schema_cache (
  datasource_id, schema_data, schema_version, schema_name, created_time, updated_time
)
SELECT ds.id,
  '[{"table_name":"v13_ro_object","owner":"public","object_type":"TABLE","columns":[{"column_name":"id"},{"column_name":"name"}]}]'::jsonb,
  'v13', 'public', now(), now()
FROM data_source ds
WHERE ds.name = 'V13 只读演示数据源'
  AND NOT EXISTS (
    SELECT 1 FROM schema_cache sc WHERE sc.datasource_id = ds.id
  );

-- 7) 头类：source_table 决定资产键（public.v13_ro_object ⇒ owner=public）。
INSERT INTO ontology_class (
  class_name, source_table, object_type, created_by,
  created_time, updated_time, version, valid_from
)
SELECT 'V13 只读演示对象头类', 'public.v13_ro_object', 'Master', 'admin',
  now(), now(), 1, now()
WHERE NOT EXISTS (
  SELECT 1 FROM ontology_class c WHERE c.class_name = 'V13 只读演示对象头类'
);

-- 8) 绑定头类的业务对象（非 admin 需资产授权才可见 ⇒ 只读场景可见对象）。
INSERT INTO business_object (
  code, name, header_class_id, primary_domain_id, created_by, created_time, updated_time
)
SELECT 'V13D01RO', '只读视角演示业务对象', c.id, 'UI06DOM', 'admin', now(), now()
FROM ontology_class c
WHERE c.class_name = 'V13 只读演示对象头类'
  AND NOT EXISTS (SELECT 1 FROM business_object b WHERE b.code = 'V13D01RO');

-- 9) 资产授权：asset_key IS NULL ⇒ 全表授权（只读身份可查询该对象）。
INSERT INTO data_permission_asset_grant (
  subject_type, subject_id, datasource_id, asset_key,
  object_type, owner_name, object_name, created_time, updated_time
)
SELECT 'USER', u.id, ds.id, NULL, 'UNKNOWN', '', '', now(), now()
FROM users u, data_source ds
WHERE u.username = 'v13viewer' AND ds.name = 'V13 只读演示数据源'
ON CONFLICT DO NOTHING;

COMMIT;
