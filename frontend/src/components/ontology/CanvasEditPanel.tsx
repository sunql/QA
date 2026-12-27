/** ONT-07 · 画布右侧面板（节点详情 + 草稿编辑 + 待保存队列 + 影响预览）。
 *
 * 只做展示与表单状态；网络调用由 ``CanvasTab`` 负责：
 * - **改父类**：选新父类 → 预览影响 → 提交草稿（既有流程）；
 * - **新增语义关系**：选关系类型 + 目标类 → 加入待保存编辑（C1 的
 *   ``SEMANTIC_RELATION / CREATE`` 契约）；
 * - **撤销连线**：对选中对象的既有语义关系加入 ``DELETE_RELATION``
 *   待保存编辑（只落草稿，生效版不变）；
 * - **撤销 / 重做**：只作用于**待保存编辑队列**（内存栈），不影响生效数据；
 * - **只读用户**：一切写按钮（提交草稿 / 添加关系 / 撤销连线 / 撤销重做）
 *   不渲染；预览影响仍可用（零写入）。
 */

import { useEffect, useState } from "react";
import {
  Alert,
  Button,
  Descriptions,
  Select,
  Space,
  Table,
  Tag,
  Tooltip,
  Typography,
} from "antd";
import { useTranslation } from "../../i18n";
import type {
  CanvasDraft,
  CanvasEdge,
  CanvasEdit,
  CanvasIssue,
  CanvasNodeDetail,
  CanvasValidation,
} from "../../types/ontologyCanvas";
import { SEMANTIC_RELATION_TYPE_OPTIONS } from "../../types/ontology";
import { classCodeFromObjectKey } from "../../utils/ontologyObjectKey";
import { AppNavLink } from "../AppNavLink";
import {
  buildDraftManagementPath,
  isKnowledgeDraftKey,
} from "../../utils/draftLinks";

const { Paragraph: TextBlock, Text } = Typography;

interface CanvasEditPanelProps {
  detail: CanvasNodeDetail;
  relationEdges: CanvasEdge[];
  classCandidates: { value: string; label: string }[];
  isAdmin: boolean;
  validation: CanvasValidation | null;
  draftKey: string | null;
  reopenedDraft: CanvasDraft | null;
  pendingEdits: CanvasEdit[];
  redoCount: number;
  onClose: () => void;
  onPreview: (edits: CanvasEdit[]) => void;
  onSubmit: (edits: CanvasEdit[]) => void;
  onPushEdit: (edit: CanvasEdit) => void;
  onUndo: () => void;
  onRedo: () => void;
  onReopenDraft: () => void;
}

function describeEdit(edit: CanvasEdit): string {
  if (edit.kind === "CREATE_RELATION" || edit.kind === "DELETE_RELATION") {
    return `${edit.kind} ${edit.sourceCode} -[${edit.relationType ?? ""}]-> ${
      edit.targetCode ?? ""
    }`;
  }
  return `${edit.kind} ${edit.sourceCode} -> ${edit.targetCode ?? ""}`;
}

function edgeTripleKey(
  sourceCode: string,
  relationType: string,
  targetCode: string,
): string {
  return `${sourceCode}#${relationType}#${targetCode}`;
}

function revokeEditFromEdge(edge: CanvasEdge): CanvasEdit {
  return {
    kind: "DELETE_RELATION",
    sourceCode: classCodeFromObjectKey(edge.sourceKey) ?? edge.sourceKey,
    targetCode: classCodeFromObjectKey(edge.targetKey) ?? edge.targetKey,
    relationType: edge.relationType ?? edge.label,
  };
}

export default function CanvasEditPanel({
  detail,
  relationEdges,
  classCandidates,
  isAdmin,
  validation,
  draftKey,
  reopenedDraft,
  pendingEdits,
  redoCount,
  onClose,
  onPreview,
  onSubmit,
  onPushEdit,
  onUndo,
  onRedo,
  onReopenDraft,
}: CanvasEditPanelProps): JSX.Element {
  const { t } = useTranslation();
  const [parentCode, setParentCode] = useState<string | null>(null);
  const [relationType, setRelationType] = useState<string | null>(null);
  const [relationTarget, setRelationTarget] = useState<string | null>(null);

  useEffect(() => {
    setParentCode(null);
    setRelationType(null);
    setRelationTarget(null);
  }, [detail.objectKey]);

  // 提交成功（草稿键变化）后清空表单 ⇒ 避免同一父类编辑被再次提交。
  useEffect(() => {
    if (!draftKey) return;
    setParentCode(null);
    setRelationType(null);
    setRelationTarget(null);
  }, [draftKey]);

  const parentEdit: CanvasEdit | null = parentCode
    ? {
        kind: "SET_PARENT",
        sourceCode: detail.code,
        targetCode: parentCode,
        baseDigest: detail.baseDigest ?? null,
      }
    : null;
  // 父类编辑与关系队列**一起提交**（不能静默丢弃已选的父类）。
  const effectiveEdits: CanvasEdit[] = parentEdit
    ? [parentEdit, ...pendingEdits]
    : pendingEdits;

  const pendingDeleteKeys = new Set(
    pendingEdits
      .filter((edit) => edit.kind === "DELETE_RELATION")
      .map((edit) =>
        edgeTripleKey(
          edit.sourceCode,
          edit.relationType ?? "",
          edit.targetCode ?? "",
        ),
      ),
  );

  const handlePreview = (): void => {
    if (effectiveEdits.length === 0) return;
    onPreview(effectiveEdits);
  };

  const handleSubmit = (): void => {
    if (effectiveEdits.length === 0) return;
    onSubmit(effectiveEdits);
  };

  const handleAddRelation = (): void => {
    if (!relationType || !relationTarget) return;
    onPushEdit({
      kind: "CREATE_RELATION",
      sourceCode: detail.code,
      targetCode: relationTarget,
      relationType,
    });
    setRelationType(null);
    setRelationTarget(null);
  };

  const relationTypeOptions = SEMANTIC_RELATION_TYPE_OPTIONS.map((option) => ({
    value: option.value,
    label: t(`enums.semanticRelationType.${option.labelKey}`),
  }));

  return (
    <div style={{ marginTop: 16 }}>
      <Descriptions
        size="small"
        bordered
        column={3}
        title={t("forms.ontology.canvas.detailTitle", { code: detail.code })}
        extra={
          <Button size="small" onClick={onClose}>
            {t("common.close")}
          </Button>
        }
      >
        <Descriptions.Item label={t("forms.ontology.canvas.column.code")}>
          {detail.code}
        </Descriptions.Item>
        <Descriptions.Item label={t("forms.ontology.canvas.column.name")}>
          {detail.alias ?? t("common.dash")}
        </Descriptions.Item>
        <Descriptions.Item label={t("forms.ontology.canvas.column.parent")}>
          {detail.parentCode ?? t("common.dash")}
        </Descriptions.Item>
        <Descriptions.Item label={t("forms.ontology.canvas.column.properties")}>
          {detail.properties.length}
        </Descriptions.Item>
        <Descriptions.Item label={t("forms.ontology.canvas.column.joins")}>
          {detail.joins.length}
        </Descriptions.Item>
        <Descriptions.Item label={t("forms.ontology.canvas.column.knowledge")}>
          {detail.knowledge.length}
        </Descriptions.Item>
      </Descriptions>

      <Space wrap style={{ marginTop: 12 }}>
        <Select
          showSearch
          data-testid="canvas-parent-select"
          style={{ minWidth: 220 }}
          placeholder={t("forms.ontology.canvas.newParentPlaceholder")}
          value={parentCode}
          onChange={(value) => setParentCode(value ?? null)}
          options={classCandidates}
        />
        <Button onClick={handlePreview} disabled={effectiveEdits.length === 0}>
          {t("forms.ontology.canvas.previewImpact")}
        </Button>
        {isAdmin && (
          <Button
            type="primary"
            onClick={handleSubmit}
            disabled={effectiveEdits.length === 0}
          >
            {t("forms.ontology.canvas.submitDraft")}
          </Button>
        )}
      </Space>

      {isAdmin && (
        <div style={{ marginTop: 12 }}>
          <Text strong>{t("forms.ontology.canvas.relationTitle")}</Text>
          <Space wrap style={{ marginLeft: 8 }}>
            <Select
              data-testid="canvas-relation-type-select"
              style={{ minWidth: 180 }}
              placeholder={t("forms.ontology.canvas.relationTypePlaceholder")}
              value={relationType}
              onChange={(value) => setRelationType(value ?? null)}
              options={relationTypeOptions}
            />
            <Select
              showSearch
              data-testid="canvas-relation-target-select"
              style={{ minWidth: 180 }}
              placeholder={t("forms.ontology.canvas.relationTargetPlaceholder")}
              value={relationTarget}
              onChange={(value) => setRelationTarget(value ?? null)}
              options={classCandidates}
            />
            <Button
              onClick={handleAddRelation}
              disabled={!relationType || !relationTarget}
            >
              {t("forms.ontology.canvas.addRelation")}
            </Button>
          </Space>
        </div>
      )}

      <div style={{ marginTop: 12 }}>
        <Text strong>{t("forms.ontology.canvas.relationEdgesTitle")}</Text>
        {relationEdges.length === 0 ? (
          <Text type="secondary" style={{ marginLeft: 8 }}>
            {t("forms.ontology.canvas.noRelationEdges")}
          </Text>
        ) : (
          <ul style={{ margin: "4px 0 0", paddingLeft: 18 }}>
            {relationEdges.map((edge) => {
              const edit = revokeEditFromEdge(edge);
              const alreadyPending = pendingDeleteKeys.has(
                edgeTripleKey(
                  edit.sourceCode,
                  edit.relationType ?? "",
                  edit.targetCode ?? "",
                ),
              );
              return (
                <li key={edge.objectKey}>
                  <Text code>{edge.objectKey}</Text>
                  {isAdmin && (
                    <Button
                      size="small"
                      style={{ marginLeft: 8 }}
                      disabled={alreadyPending}
                      onClick={() => onPushEdit(edit)}
                    >
                      {t("forms.ontology.canvas.revokeRelation")}
                    </Button>
                  )}
                </li>
              );
            })}
          </ul>
        )}
      </div>

      {isAdmin && (
        <div style={{ marginTop: 12 }}>
          <Space wrap>
            <Text strong>
              {t("forms.ontology.canvas.pendingEdits", {
                count: pendingEdits.length,
              })}
            </Text>
            <Button
              size="small"
              onClick={onUndo}
              disabled={pendingEdits.length === 0}
            >
              {t("forms.ontology.canvas.undo")}
            </Button>
            <Button size="small" onClick={onRedo} disabled={redoCount === 0}>
              {t("forms.ontology.canvas.redo")}
            </Button>
          </Space>
          {pendingEdits.length > 0 && (
            <ul style={{ margin: "4px 0 0", paddingLeft: 18 }}>
              {pendingEdits.map((edit, index) => (
                <li key={`${describeEdit(edit)}-${index}`}>
                  <Text code>{describeEdit(edit)}</Text>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}

      {validation && (
        <div style={{ marginTop: 12 }}>
          <Alert
            type={validation.ok ? "success" : "warning"}
            showIcon
            message={
              validation.ok
                ? t("forms.ontology.canvas.validationOk")
                : t("forms.ontology.canvas.validationFailed")
            }
            description={
              <ul style={{ margin: 0, paddingLeft: 18 }}>
                {validation.issues.map((issue: CanvasIssue, index) => (
                  <li key={`${issue.code}-${index}`}>
                    <Tag color="red">{issue.code}</Tag>
                    {issue.message}
                    {issue.fixHint ? ` — ${issue.fixHint}` : ""}
                  </li>
                ))}
              </ul>
            }
          />
          <TextBlock style={{ marginTop: 8, marginBottom: 0 }}>
            <Text type="secondary">
              {t("forms.ontology.canvas.affectedEdges")}:{" "}
              {validation.affectedEdgeKeys.length}
            </Text>
          </TextBlock>
        </div>
      )}

      {draftKey && (
        <Alert
          style={{ marginTop: 12 }}
          type="info"
          showIcon
          message={t("forms.ontology.canvas.draftSaved")}
          description={
            <Space wrap>
              <Text code>{draftKey}</Text>
              <Button size="small" onClick={onReopenDraft}>
                {t("forms.ontology.canvas.reopenDraft")}
              </Button>
              {isKnowledgeDraftKey(draftKey) ? (
                <AppNavLink
                  to={buildDraftManagementPath(draftKey)}
                  testId="ontology-canvas-open-draft-management"
                >
                  {t("forms.ontology.canvas.openDraftManagement")}
                </AppNavLink>
              ) : null}
            </Space>
          }
        />
      )}

      {reopenedDraft && (
        <Alert
          style={{ marginTop: 12 }}
          type="success"
          showIcon
          message={t("forms.ontology.canvas.reopenedDraft", {
            count: reopenedDraft.items.length,
          })}
          description={
            <ul style={{ margin: 0, paddingLeft: 18 }}>
              {reopenedDraft.items.map((item) => (
                <li key={item.id}>
                  <Text code>
                    {item.kind}/{item.operation}
                  </Text>{" "}
                  {JSON.stringify(item.payload)}
                </li>
              ))}
            </ul>
          }
        />
      )}

      {detail.properties.length > 0 && (
        <Table
          style={{ marginTop: 12 }}
          rowKey="objectKey"
          size="small"
          pagination={false}
          dataSource={detail.properties}
          columns={[
            { title: t("forms.ontology.canvas.column.code"), dataIndex: "code" },
            {
              title: t("forms.ontology.canvas.column.name"),
              dataIndex: "alias",
              render: (value: string | null) => value ?? t("common.dash"),
            },
            { title: t("forms.ontology.canvas.column.dataType"), dataIndex: "dataType" },
            {
              title: t("forms.ontology.canvas.column.refClass"),
              dataIndex: "refClassCode",
              render: (value: string | null) =>
                value ? (
                  <Tooltip title={value}>
                    <Tag>{value}</Tag>
                  </Tooltip>
                ) : (
                  t("common.dash")
                ),
            },
          ]}
        />
      )}
    </div>
  );
}
