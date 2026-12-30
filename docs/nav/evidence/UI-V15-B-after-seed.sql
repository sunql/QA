-- UI-V15-B · V1.3「改后 V31」实拍的**补充合成数据**种子。
--
-- 目标库：postgresql://qa_user@localhost:5434/qa_metadata_test_ui06（**仅测试库**）
--   ⛔ 禁止对 5433 `qa_metadata`（生产/共享元数据库）执行本脚本。
-- 用途：补齐 UI-V15-A 改前实拍时 **BLOCKED-B03** 的前提 —— 卡片上的
--       **真实**发布状态（权威指针 `business_object.published_release_id`
--       → `semantic_release.status='ACTIVE'` ⇒ 对外 `publishStatus=PUBLISHED`）
--       与**真实**责任归属（头表类 `ontology_class.responsible_department`
--       / `responsible_user` → 服务端解析显示名）。
--
-- 内容全部为合成数据，不含任何真实客户数据。
--
-- 口径依据（源码）：
--   · 发布指针写侧：backend/app/services/business_object_publish.py
--     （ACTIVE → PUBLISHED；指针为空 ⇒ null = 未知，回退「待维护」）
--   · 责任来源：backend/app/services/business_object_responsibility.py
--     （责任部门 = organizations.code；责任人 = users.username；显示名由服务端解析）
--   · graph_label 必须 = 头表类 class_name（backend/app/services/business_object_service.py）
--   · 一个本体类只能挂一个业务对象（uq_business_object_header_class）⇒ 两个演示对象
--     各配一个头类。
--
-- ⚠️ **运维备注（实测坑）**：新增 `business_object.code` 必须**重启后端**才会进
--    `businessObjectRegistry` 缓存（warmUp 只在 lifespan 调用），否则
--    `BusinessObjectRead` 运行期校验抛 `Invalid business object code`
--    ⇒ 整个列表接口 500。**执行本脚本后必须重启后端再采集。**
--
-- 执行方式（口令只走环境变量，不入库）：
--   PGPASSWORD=*** psql -h localhost -p 5434 -U qa_user -d qa_metadata_test_ui06 \
--     -v demo_hash='<bcrypt>' -f docs/nav/evidence/UI-V15-B-after-seed.sql
--
-- 说明：脚本内**不**改 admin / v13viewer 的口令哈希（改前采集已建立的口令保持不变）；
--       `demo_hash` 只写给合成演示责任人 `v13demo`（该身份不参与登录、不授权任何叶码）。

BEGIN;

-- 0) **库名守卫**：只在 `qa_metadata_test_ui06`（5434 测试库）执行；
--    连错库（5433 `qa_metadata` 等）直接报错回滚 ⇒ 合成数据绝不落到共享/生产库。
DO $$
DECLARE
  current_db text := current_database();
BEGIN
  IF current_db <> 'qa_metadata_test_ui06' THEN
    RAISE EXCEPTION 'UI-V15-B 种子只允许在 5434 测试库 qa_metadata_test_ui06 执行，当前库=%', current_db;
  END IF;
END
$$;

-- 1) 合成责任部门（organizations.code 是责任部门的**标识**，name 是显示名）。
INSERT INTO organizations (code, name, description, created_time, updated_time, sort_order)
VALUES (
  'V13DEPT', 'V13 演示责任部门',
  'UI-V15-B 合成责任部门（仅测试库）',
  now(), now(), 100
)
ON CONFLICT (code) DO NOTHING;

-- 2) 合成责任人（users.username 是责任人的**标识**，display_name 是显示名）。
--    该身份不授任何菜单叶码、不授资产授权 ⇒ 不可见任何页面，仅作为「责任人」实体。
--    ⚠️ `enabled = false` ⇒ **不可登录**（服务端 AuthService 拒绝 disabled 用户），
--    而责任显示名解析只按 `users.username → display_name` 取值（不看 enabled）
--    ⇒ 责任人仍能正常显示，同时杜绝「拿到口令即可登录」的隐患。
INSERT INTO users (
  username, display_name, email, enabled,
  password_hash, must_change_password, created_time, updated_time
)
VALUES (
  'v13demo', 'V13 演示责任人', NULL, false,
  :'demo_hash', true, now(), now()
)
ON CONFLICT (username) DO UPDATE SET enabled = false;

-- 3) 头类 A：已发布演示对象的头表类（带责任元数据）。
INSERT INTO ontology_class (
  class_name, source_table, object_type, created_by,
  responsible_department, responsible_user,
  created_time, updated_time, version, valid_from
)
SELECT 'V13 已发布演示对象头类', 'public.v13_pub_object', 'Master', 'admin',
  'V13DEPT', 'v13demo',
  now(), now(), 1, now()
WHERE NOT EXISTS (
  SELECT 1 FROM ontology_class c WHERE c.class_name = 'V13 已发布演示对象头类'
);

-- 4) 头类 B：有责任人演示对象的头表类（带责任元数据，无发布指针 ⇒ 状态仍为「待维护」）。
INSERT INTO ontology_class (
  class_name, source_table, object_type, created_by,
  responsible_department, responsible_user,
  created_time, updated_time, version, valid_from
)
SELECT 'V13 有责任人演示对象头类', 'public.v13_resp_object', 'Master', 'admin',
  'V13DEPT', 'v13demo',
  now(), now(), 1, now()
WHERE NOT EXISTS (
  SELECT 1 FROM ontology_class c WHERE c.class_name = 'V13 有责任人演示对象头类'
);

-- 5) 语义发布（ACTIVE = 权威「已发布」来源）。
--    manifest 为自包含快照：本次发布覆盖的业务对象编码写在 businessObjects[].code。
--    manifest_hash 满足 ck_semantic_release_manifest_hash_sha256（64 位小写十六进制）。
--
--    ⚠️ 运维副作用：`semantic_release` 上有唯一索引 `uq_semantic_release_one_active`
--    （同一 domain_code 只允许一个 ACTIVE）。本行是 **global（domain_code=NULL）
--    的 ACTIVE** ⇒ 在本测试库里**后续任何 global 发布**都会被该唯一索引挡住。
--    ⇒ 用完请按 `docs/nav/evidence/UI-V15.md` §11.1 的回滚配方删除本行。
INSERT INTO semantic_release (
  domain_code, version, status, schema_version,
  manifest_json, manifest_hash, created_by, activated_time, note,
  created_time, updated_time
)
SELECT NULL, 'v13-ui15b-demo-1', 'ACTIVE', 'v2',
  '{"businessObjects":[{"code":"V13D01PUB"}],"generatedBy":"UI-V15-B"}'::jsonb,
  'f079bef3cfd6f47c98dc7f7bff7b5f6d025533469ea187151c38d023bbfdd5b8',
  'admin', now(),
  'UI-V15-B 合成演示发布（仅测试库；权威指针写入已发布对象）',
  now(), now()
WHERE NOT EXISTS (
  SELECT 1 FROM semantic_release r WHERE r.version = 'v13-ui15b-demo-1'
);

-- 6) 演示业务对象 A：**已发布**（published_release_id 指向 ACTIVE 发布）。
INSERT INTO business_object (
  code, name, header_class_id, graph_label, primary_domain_id,
  published_release_id, description, created_by, created_time, updated_time
)
SELECT 'V13D01PUB', '已发布演示业务对象', c.id, c.class_name, 'UI06DOM',
  r.id,
  'UI-V15-B 合成已发布对象（权威发布指针 ⇒ 卡片显示真实已发布状态）',
  'admin', now(), now()
FROM ontology_class c, semantic_release r
WHERE c.class_name = 'V13 已发布演示对象头类'
  AND r.version = 'v13-ui15b-demo-1'
  AND NOT EXISTS (SELECT 1 FROM business_object b WHERE b.code = 'V13D01PUB');

-- 7) 演示业务对象 B：**有责任人、无发布指针**（状态仍是「待维护」⇒ 对照两种状态并存）。
INSERT INTO business_object (
  code, name, header_class_id, graph_label, primary_domain_id,
  description, created_by, created_time, updated_time
)
SELECT 'V13D01RESP', '有责任人演示业务对象', c.id, c.class_name, 'PROCUREMENT',
  'UI-V15-B 合成有责任人对象（无发布指针 ⇒ 状态仍为待维护）',
  'admin', now(), now()
FROM ontology_class c
WHERE c.class_name = 'V13 有责任人演示对象头类'
  AND NOT EXISTS (SELECT 1 FROM business_object b WHERE b.code = 'V13D01RESP');

COMMIT;
