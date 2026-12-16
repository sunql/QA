/** 本体类**详情抽屉**（V1.2 计划 §3.1「标题进入类详情」）。
 *
 * 为什么是抽屉而不是路由：仓内**没有「类详情」路由**（本体类的详情都在本体管理页
 * 内），新开一条路由会牵出深链、菜单守卫、面包屑与 ACL 入口；抽屉与既有的
 * 「管理本体类」抽屉同款，改动面最小。
 *
 * 内容：类自身字段（编码/别名/源表/对象类型/责任部门/责任人/父类/描述/版本/时间）
 * + **该类的属性清单**（属性 API：\`GET /ontology/classes/{id}/properties\`）。
 */

import { useEffect, useState } from "react";
import { Descriptions, Drawer, Table, Tag, Spin } from "antd";
import { useTranslation } from "react-i18next";
import { listPropertiesByClass } from "../../api/ontology";
import type { OntologyProperty } from "../../types/ontology";
import type { OntologyClassCard } from "../../types/ontologyClassGrouping";

export interface ClassDetailDrawerProps {
  /** 卡片数据（含责任部门/责任人/缺项）；null = 关闭 */
  card: OntologyClassCard | null;
  onClose: () => void;
}

export default function ClassDetailDrawer({
  card,
  onClose,
}: ClassDetailDrawerProps): JSX.Element {
  const { t } = useTranslation();
  const [properties, setProperties] = useState<OntologyProperty[] | null>(null);

  useEffect(() => {
    if (!card) {
      setProperties(null);
      return;
    }
    let cancelled = false;
    setProperties(null);
    void listPropertiesByClass(card.id)
      .then((rows) => {
        if (!cancelled) setProperties(rows);
      })
      .catch(() => {
        if (!cancelled) setProperties([]);
      });
    return () => {
      cancelled = true;
    };
  }, [card]);

  return (
    <Drawer
      open={card != null}
      onClose={onClose}
      width={720}
      title={card ? card.className : ""}
      data-testid="ontology-class-detail-drawer"
      destroyOnHidden
    >
      {card ? (
        <>
          <Descriptions
            size="small"
            column={1}
            items={[
              { key: "name", label: t("forms.ontology.classLabels.className"), children: card.className },
              {
                key: "alias",
                label: t("forms.ontology.classLabels.classAlias"),
                children: card.classAlias ?? t("common.dash"),
              },
              {
                key: "sourceTable",
                label: t("forms.ontology.classLabels.sourceTable"),
                children: card.sourceTable ?? t("common.dash"),
              },
              {
                key: "objectType",
                label: t("forms.ontology.classLabels.objectType"),
                children: card.objectType ?? t("common.dash"),
              },
              {
                key: "department",
                label: t("ontologyClassCard.field.department"),
                children:
                  card.responsibleDepartmentName ?? card.responsibleDepartment ?? t("common.dash"),
              },
              {
                key: "user",
                label: t("ontologyClassCard.field.user"),
                children: card.responsibleUserName ?? card.responsibleUser ?? t("common.dash"),
              },
              {
                key: "description",
                label: t("forms.ontology.classLabels.description"),
                children: card.description ?? t("common.dash"),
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
      ) : null}
    </Drawer>
  );
}
