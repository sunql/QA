-- B5 · INT-08 · C06/C08 恢复演练：授权与撤权样本（仅隔离测试库）
-- 幂等：主键/唯一键上的活动授权用 ON CONFLICT DO NOTHING；撤权审计按 outbox_id 固定值仅插一次（audit_log 不可删改）。
BEGIN;
DELETE FROM organizations WHERE code = 'PROBE-B5';

INSERT INTO menu_config (code, label_key, path, sort_order, visible, created_time, updated_time)
VALUES ('b5_restore_menu', 'b5.restore.menu', '/b5-restore', 0, true, now(), now())
ON CONFLICT (code) DO NOTHING;

INSERT INTO roles (code, name, description, created_time, updated_time)
VALUES ('B5_RESTORE_ROLE', 'B5 恢复演练角色', 'INT-08 restore drill', now(), now())
ON CONFLICT (code) DO NOTHING;

INSERT INTO data_source (name, type, host, port, database_name, username, password_encrypted,
                         description, is_active, is_default, created_by, created_time, updated_time)
VALUES ('B5 恢复演练数据源', 'POSTGRESQL', '127.0.0.1', 5432, 'b5_restore_db', 'b5_user', 'encrypted-placeholder',
        'INT-08 restore drill', true, false, 'qa_b03_restore_owner', now(), now())
ON CONFLICT (name) DO NOTHING;

-- 活动授权（恢复后必须原样存在）
INSERT INTO user_roles (user_id, role_id)
SELECT u.id, r.id FROM users u, roles r
WHERE u.username = 'qa_b03_restore_owner' AND r.code = 'B5_RESTORE_ROLE'
ON CONFLICT DO NOTHING;

INSERT INTO permission_grant (subject_type, subject_id, menu_code, created_time, updated_time)
SELECT 'ROLE', r.id, 'b5_restore_menu', now(), now() FROM roles r WHERE r.code = 'B5_RESTORE_ROLE'
ON CONFLICT DO NOTHING;

INSERT INTO data_permission_grant (subject_type, subject_id, datasource_id, table_name, created_time, updated_time)
SELECT 'ROLE', r.id, d.id, 'b5_restore_table_active', now(), now()
FROM roles r, data_source d
WHERE r.code = 'B5_RESTORE_ROLE' AND d.name = 'B5 恢复演练数据源'
ON CONFLICT DO NOTHING;

INSERT INTO data_permission_asset_grant
  (subject_type, subject_id, datasource_id, asset_key, object_type, owner_name, object_name, created_time, updated_time)
SELECT 'ROLE', r.id, d.id, 'b5.asset.active', 'TABLE', 'public', 'b5_restore_table_active', now(), now()
FROM roles r, data_source d
WHERE r.code = 'B5_RESTORE_ROLE' AND d.name = 'B5 恢复演练数据源'
ON CONFLICT DO NOTHING;

-- 撤权样本 1：先授予资产权限再撤回（行删除 + 不可变审计 DELETE 记录）
INSERT INTO data_permission_asset_grant
  (subject_type, subject_id, datasource_id, asset_key, object_type, owner_name, object_name, created_time, updated_time)
SELECT 'ORGANIZATION', o.id, d.id, 'b5.asset.revoked', 'TABLE', 'public', 'b5_restore_table_revoked', now(), now()
FROM organizations o, data_source d
WHERE o.code = 'ORG-B03' AND d.name = 'B5 恢复演练数据源'
ON CONFLICT DO NOTHING;

INSERT INTO audit_log (entity_type, entity_id, action, actor, before_json, after_json, created_at, outbox_id, entity_id_str)
SELECT 'data_permission_asset_grant', g.id, 'DELETE', 'qa_b03_restore_owner',
       jsonb_build_object('subjectType', g.subject_type, 'subjectId', g.subject_id,
                          'datasourceId', g.datasource_id, 'assetKey', g.asset_key,
                          'revokedBy', 'b5-restore-drill'),
       NULL, now(), 990501, g.asset_key
FROM data_permission_asset_grant g
WHERE g.asset_key = 'b5.asset.revoked'
  AND NOT EXISTS (SELECT 1 FROM audit_log a WHERE a.outbox_id = 990501);

DELETE FROM data_permission_asset_grant WHERE asset_key = 'b5.asset.revoked';

-- 撤权样本 2：组织菜单授权撤回（行删除 + 不可变审计 DELETE 记录）
INSERT INTO permission_grant (subject_type, subject_id, menu_code, created_time, updated_time)
SELECT 'ORGANIZATION', o.id, 'b5_restore_menu', now(), now()
FROM organizations o WHERE o.code = 'ORG-B03'
ON CONFLICT DO NOTHING;

INSERT INTO audit_log (entity_type, entity_id, action, actor, before_json, after_json, created_at, outbox_id, entity_id_str)
SELECT 'permission_grant', g.id, 'DELETE', 'qa_b03_restore_owner',
       jsonb_build_object('subjectType', g.subject_type, 'subjectId', g.subject_id,
                          'menuCode', g.menu_code, 'revokedBy', 'b5-restore-drill'),
       NULL, now(), 990502, g.menu_code
FROM permission_grant g
WHERE g.subject_type = 'ORGANIZATION' AND g.menu_code = 'b5_restore_menu'
  AND NOT EXISTS (SELECT 1 FROM audit_log a WHERE a.outbox_id = 990502);

DELETE FROM permission_grant WHERE subject_type = 'ORGANIZATION' AND menu_code = 'b5_restore_menu';
COMMIT;
