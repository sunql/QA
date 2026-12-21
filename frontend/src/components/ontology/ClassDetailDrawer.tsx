/** 本体类**详情抽屉**（V1.2 计划 §3.1「标题进入类详情」+ ONT-01「详情直接访问复核」）。
 *
 * 为什么是抽屉而不是路由：仓内**没有「类详情」路由**（本体类的详情都在本体管理页
 * 内），新开一条路由会牵出深链、菜单守卫、面包屑与 ACL 入口；抽屉与既有的
 * 「管理本体类」抽屉同款，改动面最小。
 *
 * **深链**：本体管理页把选中类写进 URL（``?classId=<id>``）⇒ 复制链接即可直达
 * 详情；关抽屉时移除该参数。
 *
 * **权限**：类本体与属性清单都走 ``GET /ontology/classes/{id}[/properties]``
 * ⇒ 与列表/卡片**同口径（读开放）**：本体类是共享知识资产，只有**写**受
 * owner ACL 约束（见 ``test_ontology_class_property_write_gate``）。
 * ⇒ 抽屉**不**做读侧过滤（那会把共享知识改成部门私有）；服务端若真的
 * 返回 403 / 404，抽屉分别给出「无权」/「不存在」提示，**不留永久 loading**。
 */

import { useEffect, useState } from "react";
import { Alert, Descriptions, Drawer, Table, Tag, Spin } from "antd";
import { useTranslation } from "react-i18next";
import { getClass, listPropertiesByClass } from "../../api/ontology";
import type { OntologyClass, OntologyProperty } from "../../types/ontology";
import type { OntologyClassCard } from "../../types/ontologyClassGrouping";

export interface ClassDetailDrawerProps {
  /** 详情类 id；null = 关闭 */
  classId: number | null;
  /** 卡片数据（可选）：带**解析好的**部门/责任人显示名，避免抽屉里显示编码 */
  card?: OntologyClassCard | null;
  onClose: () => void;
}

function _statusOf(err: unknown): number | null {
  const resp = (err as { response?: { status?: number } } | null)?.response;
  return resp?.status ?? null;
}

export default function ClassDetailDrawer({
  classId,
  card,
  onClose,
}: ClassDetailDrawerProps): JSX.Element {
  const { t } = useTranslation();
  const [entity, setEntity] = useState<OntologyClass | null>(null);
  const [properties, setProperties] = useState<OntologyProperty[] | null>(null);
  const [denied, setDenied] = useState(false);
  /** 加载失败（404 非法链接 / 断网 / 5xx）—— 与「无权」区分，避免永久 loading。 */
  const [failure, setFailure] = useState<number | null>(null);

  useEffect(() => {
    if (classId == null) {
      setEntity(null);
      setProperties(null);
      setDenied(false);
      setFailure(null);
      return;
    }
    let cancelled = false;
    setEntity(null);
    setProperties(null);
    setDenied(false);
    setFailure(null);
    void (async () => {
      try {
        const [cls, props] = await Promise.all([
          getClass(classId),
          listPropertiesByClass(classId),
        ]);
        if (cancelled) return;
        setEntity(cls);
        setProperties(props);
      } catch (err) {
        if (cancelled) return;
        // 403 ⇒ 读侧复核拒绝（深链直达无权类也走这里）；
        // 其余（404 非法链接 / 断网 / 5xx）⇒ 失败提示，**不得停在 loading**。
        const status = _statusOf(err);
        setDenied(status === 403);
        setFailure(status === 403 ? null : status ?? 0);
        setProperties([]);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [classId]);

  const departmentName =
    card?.responsibleDepartmentName ?? entity?.responsibleDepartment ?? null;
  const userName = card?.responsibleUserName ?? entity?.responsibleUser ?? null;

  return (
    <Drawer
      open={classId != null}
      onClose={onClose}
      width={720}
      title={entity?.className ?? card?.className ?? ""}
      data-testid="ontology-class-detail-drawer"
      destroyOnHidden
    >
      {denied ? (
        <Alert
          type="error"
          showIcon
          message={t("ontologyClassCard.detail.denied")}
          data-testid="ontology-class-detail-denied"
        />
      ) : failure !== null ? (
        <Alert
          type="error"
          showIcon
          message={
            failure === 404
              ? t("ontologyClassCard.detail.notFound")
              : t("ontologyClassCard.detail.loadFailed")
          }
          data-testid="ontology-class-detail-error"
        />
      ) : !entity ? (
        <Spin />
      ) : (
        <>
          <Descriptions
            size="small"
            column={1}
            items={[
              {
                key: "name",
                label: t("forms.ontology.classLabels.className"),
                children: entity.className,
              },
              {
                key: "alias",
                label: t("forms.ontology.classLabels.classAlias"),
                children: entity.classAlias ?? t("common.dash"),
              },
              {
                key: "sourceTable",
                label: t("forms.ontology.classLabels.sourceTable"),
                children: entity.sourceTable ?? t("common.dash"),
              },
              {
                key: "objectType",
                label: t("forms.ontology.classLabels.objectType"),
                children: entity.objectType ?? t("common.dash"),
              },
              {
                key: "department",
                label: t("ontologyClassCard.field.department"),
                children: departmentName ?? t("common.dash"),
              },
              {
                key: "user",
                label: t("ontologyClassCard.field.user"),
                children: userName ?? t("common.dash"),
              },
              {
                key: "description",
                label: t("forms.ontology.classLabels.description"),
                children: entity.description ?? t("common.dash"),
              },
            ]}
          />
          <div style={{ marginTop: 16 }}>
            <h4 style={{ margin: "0 0 8px" }}>
              {t("ontologyClassCard.detail.propertiesTitle")}
            </h4>
            {properties === null ? (
              <Spin />
            ) : properties.length === 0 ? (
              <div>{t("ontologyClassCard.detail.noProperties")}</div>
            ) : (
              <Table
                size="small"
                rowKey="id"
                dataSource={properties}
                pagination={false}
                // 同五 Tab 口径（2026-12-21）：显式合计宽（抽屉宽 ~560 ⇒ 合计 540
                // ⇒ 不出横向滚动条）+ .cell-wrap（换行 + 上下居中）
                scroll={{ x: 540 }}
                className="cell-wrap"
                columns={[
                  {
                    title: t("forms.ontology.propertyColumns.propertyName"),
                    dataIndex: "propertyName",
                    width: 140,
                  },
                  {
                    title: t("forms.ontology.propertyColumns.propertyAlias"),
                    dataIndex: "propertyAlias",
                    width: 120,
                  },
                  {
                    title: t("forms.ontology.propertyColumns.dataType"),
                    dataIndex: "dataType",
                    width: 90,
                  },
                  {
                    title: t("ontologyClassCard.detail.keys"),
                    width: 70,
                    render: (_: unknown, row: OntologyProperty) => (
                      <>
                        {row.isPrimaryKey ? (
                          <Tag color="blue">{t("ontologyClassCard.detail.primaryKey")}</Tag>
                        ) : null}
                        {row.isForeignKey ? (
                          <Tag color="purple">{t("ontologyClassCard.detail.foreignKey")}</Tag>
                        ) : null}
                      </>
                    ),
                  },
                  {
                    title: t("forms.ontology.propertyColumns.sourceColumn"),
                    dataIndex: "sourceColumn",
                    width: 120,
                  },
                ]}
              />
            )}
          </div>
        </>
      )}
    </Drawer>
  );
}
