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
 * ⇒ 服务端按 owner ACL 复核（与列表/卡片同一口径）⇒ 无权查看 ⇒ 抽屉内提示，
 * 不返回数据（深链直达也拦得住）。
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

  useEffect(() => {
    if (classId == null) {
      setEntity(null);
      setProperties(null);
      setDenied(false);
      return;
    }
    let cancelled = false;
    setEntity(null);
    setProperties(null);
    setDenied(false);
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
        // 403 ⇒ 读侧 ACL 复核拒绝（深链直达无权类也走这里）
        setDenied(_statusOf(err) === 403);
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
                scroll={{ x: "max-content" }}
                columns={[
                  {
                    title: t("forms.ontology.propertyColumns.propertyName"),
                    dataIndex: "propertyName",
                  },
                  {
                    title: t("forms.ontology.propertyColumns.propertyAlias"),
                    dataIndex: "propertyAlias",
                  },
                  {
                    title: t("forms.ontology.propertyColumns.dataType"),
                    dataIndex: "dataType",
                    width: 110,
                  },
                  {
                    title: t("ontologyClassCard.detail.keys"),
                    width: 130,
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
