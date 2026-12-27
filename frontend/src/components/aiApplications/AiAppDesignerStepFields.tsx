/** APP-01 · 设计器**每一步的输入项**（按用户心智分组 + 标注归属模块）。
 *
 * 规范：《界面可用性与可理解性规范》§3.1 / §3.2 / §3.3
 * - 每个输入项标出**它归哪个域管**（应用元信息 / 本体 / 模型 / 授权 / 查询）；
 * - 分组按**用户理解的功能域**，不按后端模块或数据表；
 * - 「留空会怎样」「依赖上一步」写在字段旁。
 *
 * 单独成文件：`AiAppDesignerWizard.tsx` 已接近 800 行上限。
 */
import { Descriptions, Empty, Input, Select, Space, Typography } from "antd";
import { useTranslation } from "../../i18n";
import AiAppFieldGuide from "./AiAppFieldGuide";
import AiAppOwnerScopeFields from "./AiAppOwnerScopeFields";
import type { CatalogOptions } from "./aiAppCatalogOptions";
import type {
  AiAppDesignerManifest,
  AiAppDesignerSelections,
} from "../../types/aiApplications";

export interface AiAppDesignerStepFieldsProps {
  /** 当前步骤码（`BASIC` / `OBJECTS` / …）。 */
  step: string;
  appKey: string;
  draftVersionNo: number | null;
  owner: string | null;
  organizationScope: string | null;
  busy: boolean;
  selections: AiAppDesignerSelections;
  options: CatalogOptions;
  manifest: AiAppDesignerManifest | null;
  onPatch: (changes: Partial<AiAppDesignerSelections>) => void;
  onOwnerChange: (owner: string | null) => void;
  onOrganizationScopeChange: (organizationScope: string | null) => void;
}

/** 指标下拉的取值形如 `M1@v1.0` ⇒ 反解成 `{metricCode, version}`。 */
function parseMetricValue(entry: string): { metricCode: string; version: string | null } {
  const [metricCode, version] = entry.split("@");
  return { metricCode, version: version || null };
}

export default function AiAppDesignerStepFields({
  step,
  appKey,
  draftVersionNo,
  owner,
  organizationScope,
  busy,
  selections,
  options,
  manifest,
  onPatch,
  onOwnerChange,
  onOrganizationScopeChange,
}: AiAppDesignerStepFieldsProps) {
  const { t } = useTranslation();

  switch (step) {
    case "BASIC":
      return (
        <Space direction="vertical" size={12} style={{ width: "100%" }}>
          <Descriptions size="small" column={{ xs: 1, sm: 2 }}>
            <Descriptions.Item label={t("aiApplications.appKey")}>
              {appKey}
            </Descriptions.Item>
            <Descriptions.Item label={t("aiApplications.designer.draftVersion")}>
              {draftVersionNo ?? t("aiApplications.designer.noDraft")}
            </Descriptions.Item>
          </Descriptions>
          <AiAppFieldGuide
            label={t("aiApplications.designer.ownerScopeLabel")}
            module="meta"
            hint={t("aiApplications.fieldGuide.ownerHint")}
          >
            <AiAppOwnerScopeFields
              owner={owner}
              organizationScope={organizationScope}
              disabled={busy}
              onOwnerChange={onOwnerChange}
              onOrganizationScopeChange={onOrganizationScopeChange}
            />
          </AiAppFieldGuide>
        </Space>
      );
    case "OBJECTS":
      return (
        <AiAppFieldGuide
          label={t("aiApplications.designer.objects")}
          module="ontology"
          hint={t("aiApplications.fieldGuide.objectsHint")}
        >
          <Select
            mode="multiple"
            data-testid="ai-designer-objects"
            aria-label={t("aiApplications.designer.objects")}
            style={{ width: "100%" }}
            options={options.objects}
            value={selections.objectCodes}
            onChange={(value: string[]) => onPatch({ objectCodes: value })}
          />
        </AiAppFieldGuide>
      );
    case "KNOWLEDGE_METRICS":
      return (
        <Space direction="vertical" size={12} style={{ width: "100%" }}>
          <AiAppFieldGuide
            label={t("aiApplications.designer.metrics")}
            module="ontology"
            hint={t("aiApplications.fieldGuide.metricsHint")}
          >
            <Select
              mode="multiple"
              data-testid="ai-designer-metrics"
              aria-label={t("aiApplications.designer.metrics")}
              style={{ width: "100%" }}
              options={options.metrics}
              value={selections.metrics.map(
                (item) => `${item.metricCode}@${item.version ?? ""}`,
              )}
              onChange={(value: string[]) =>
                onPatch({
                  metrics: value.map((entry) => parseMetricValue(entry)),
                })
              }
            />
          </AiAppFieldGuide>
          <AiAppFieldGuide
            label={t("aiApplications.designer.snapshots")}
            module="ontology"
            hint={t("aiApplications.fieldGuide.snapshotsHint")}
          >
            <Select
              mode="multiple"
              data-testid="ai-designer-snapshots"
              aria-label={t("aiApplications.designer.snapshots")}
              style={{ width: "100%" }}
              options={options.snapshots}
              value={selections.snapshotIds}
              onChange={(value: string[]) => onPatch({ snapshotIds: value })}
            />
          </AiAppFieldGuide>
        </Space>
      );
    case "MODEL_PROMPT":
      return (
        <Space direction="vertical" size={12} style={{ width: "100%" }}>
          <AiAppFieldGuide
            label={t("aiApplications.designer.model")}
            module="model"
            hint={t("aiApplications.fieldGuide.modelHint")}
          >
            <Select
              data-testid="ai-designer-model"
              aria-label={t("aiApplications.designer.model")}
              style={{ width: "100%" }}
              options={options.models}
              value={selections.modelConfigId ?? undefined}
              onChange={(value: number) => onPatch({ modelConfigId: value })}
            />
          </AiAppFieldGuide>
          <AiAppFieldGuide
            label={t("aiApplications.designer.promptId")}
            module="model"
            hint={t("aiApplications.designer.promptIdHint")}
          >
            <Input
              data-testid="ai-designer-prompt-id"
              aria-label={t("aiApplications.designer.promptId")}
              placeholder={t("aiApplications.designer.promptId")}
              value={selections.promptTemplateId ?? ""}
              onChange={(event) =>
                onPatch({ promptTemplateId: event.target.value || null })
              }
            />
          </AiAppFieldGuide>
          <AiAppFieldGuide
            label={t("aiApplications.designer.prompt")}
            module="model"
            hint={t("aiApplications.fieldGuide.promptHint")}
          >
            <Input.TextArea
              data-testid="ai-designer-prompt"
              aria-label={t("aiApplications.designer.prompt")}
              rows={4}
              placeholder={t("aiApplications.designer.prompt")}
              value={selections.promptContent ?? ""}
              onChange={(event) =>
                onPatch({ promptContent: event.target.value || null })
              }
            />
          </AiAppFieldGuide>
        </Space>
      );
    case "TOOLS":
      return (
        <AiAppFieldGuide
          label={t("aiApplications.designer.tools")}
          module="auth"
          hint={t("aiApplications.fieldGuide.toolsHint")}
        >
          <Select
            mode="multiple"
            data-testid="ai-designer-tools"
            aria-label={t("aiApplications.designer.tools")}
            style={{ width: "100%" }}
            options={options.tools}
            value={selections.toolNames}
            onChange={(value: string[]) => onPatch({ toolNames: value })}
          />
        </AiAppFieldGuide>
      );
    case "ROLES":
      return (
        <Space direction="vertical" size={12} style={{ width: "100%" }}>
          <AiAppFieldGuide
            label={t("aiApplications.designer.roles")}
            module="auth"
            hint={t("aiApplications.fieldGuide.rolesHint")}
          >
            <Select
              mode="multiple"
              data-testid="ai-designer-roles"
              aria-label={t("aiApplications.designer.roles")}
              style={{ width: "100%" }}
              options={options.roles}
              value={selections.allowedRoles}
              onChange={(value: string[]) => onPatch({ allowedRoles: value })}
            />
          </AiAppFieldGuide>
          <AiAppFieldGuide
            label={t("aiApplications.designer.rules")}
            module="auth"
            hint={t("aiApplications.fieldGuide.rulesHint")}
          >
            <Select
              allowClear
              data-testid="ai-designer-rules"
              aria-label={t("aiApplications.designer.rules")}
              style={{ width: "100%" }}
              options={options.rules}
              value={
                selections.ruleCode && selections.ruleVersion
                  ? `${selections.ruleCode}@${selections.ruleVersion}`
                  : undefined
              }
              onChange={(value: string | undefined) => {
                if (value === undefined) {
                  onPatch({ ruleCode: null, ruleVersion: null });
                  return;
                }
                const [code, version] = value.split("@");
                onPatch({ ruleCode: code, ruleVersion: Number(version) });
              }}
            />
          </AiAppFieldGuide>
        </Space>
      );
    case "TRIAL_EVAL":
      return (
        <Space direction="vertical" size={12} style={{ width: "100%" }}>
          <AiAppFieldGuide
            label={t("aiApplications.designer.queryKind")}
            module="query"
            hint={t("aiApplications.fieldGuide.queryKindHint")}
          >
            <Select
              data-testid="ai-designer-query-kind"
              aria-label={t("aiApplications.designer.queryKind")}
              style={{ width: "100%" }}
              options={options.queryKinds}
              value={selections.queryKind ?? undefined}
              onChange={(value: string) => onPatch({ queryKind: value })}
            />
          </AiAppFieldGuide>
          <AiAppFieldGuide
            label={t("aiApplications.designer.dataset")}
            module="query"
            hint={t("aiApplications.fieldGuide.datasetHint")}
          >
            <Select
              data-testid="ai-designer-dataset"
              aria-label={t("aiApplications.designer.dataset")}
              style={{ width: "100%" }}
              options={options.datasets}
              value={selections.dataset ?? undefined}
              onChange={(value: string) => onPatch({ dataset: value })}
            />
          </AiAppFieldGuide>
          <AiAppFieldGuide
            label={t("aiApplications.designer.asOfDate")}
            module="query"
            hint={t("aiApplications.fieldGuide.asOfDateHint")}
          >
            <Input
              data-testid="ai-designer-as-of"
              aria-label={t("aiApplications.designer.asOfDate")}
              placeholder="YYYY-MM-DD"
              value={selections.defaultAsOfDate ?? ""}
              onChange={(event) =>
                onPatch({ defaultAsOfDate: event.target.value || null })
              }
            />
          </AiAppFieldGuide>
          {selections.queryKind === "RATIO_AGGREGATE" ? (
            <Space wrap size={12}>
              <AiAppFieldGuide
                label={t("aiApplications.designer.numerator")}
                module="query"
                hint={t("aiApplications.fieldGuide.numeratorHint")}
              >
                <Input
                  data-testid="ai-designer-numerator"
                  aria-label={t("aiApplications.designer.numerator")}
                  placeholder={t("aiApplications.designer.numerator")}
                  value={selections.numeratorMetric ?? ""}
                  onChange={(event) =>
                    onPatch({ numeratorMetric: event.target.value || null })
                  }
                />
              </AiAppFieldGuide>
              <AiAppFieldGuide
                label={t("aiApplications.designer.denominator")}
                module="query"
                hint={t("aiApplications.fieldGuide.denominatorHint")}
              >
                <Input
                  data-testid="ai-designer-denominator"
                  aria-label={t("aiApplications.designer.denominator")}
                  placeholder={t("aiApplications.designer.denominator")}
                  value={selections.denominatorMetric ?? ""}
                  onChange={(event) =>
                    onPatch({ denominatorMetric: event.target.value || null })
                  }
                />
              </AiAppFieldGuide>
            </Space>
          ) : null}
          <AiAppFieldGuide
            label={t("aiApplications.designer.evalReport")}
            module="query"
            hint={t("aiApplications.fieldGuide.evalReportHint")}
          >
            <Input
              data-testid="ai-designer-eval-report"
              aria-label={t("aiApplications.designer.evalReport")}
              placeholder={t("aiApplications.designer.evalReport")}
              value={selections.evaluationReportId ?? ""}
              onChange={(event) =>
                onPatch({ evaluationReportId: event.target.value || null })
              }
            />
          </AiAppFieldGuide>
        </Space>
      );
    default:
      return (
        <Space direction="vertical" size={8} style={{ width: "100%" }}>
          <Typography.Text strong>
            {t("aiApplications.designer.publishHint")}
          </Typography.Text>
          {manifest === null ? (
            <Empty description={t("aiApplications.designer.noPreview")} />
          ) : (
            <Descriptions size="small" column={{ xs: 1, sm: 2 }}>
              <Descriptions.Item label={t("aiApplications.digest")}>
                <Typography.Text code>
                  {manifest.manifestDigest.slice(0, 12)}
                </Typography.Text>
              </Descriptions.Item>
              <Descriptions.Item label={t("aiApplications.designer.candidate")}>
                <Typography.Text code>
                  {manifest.candidateDigest.slice(0, 12)}
                </Typography.Text>
              </Descriptions.Item>
            </Descriptions>
          )}
        </Space>
      );
  }
}
