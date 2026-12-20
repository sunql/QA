/**
 * 对象工作台的「实例与知识」面板（ONT-04 · V1.4）。
 *
 * 渐进加载：**实例列表 → 指标解释 → 制度依据 → 原件/证据**。
 * - 权限/状态均以服务端为准：无权时不显示总数与金额；无绑定 / 空 / 不可用分开；
 * - C4 未交付时如实显示「语义版本未知」，不编造指标版本；
 * - 候选不参与正式判断；过期 / 冲突 / 缺依据分开展示；
 * - 证据定位只显示脱敏定位符，不显示直接存储地址；原件通过需鉴权的站内预览页打开。
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  Button,
  Card,
  Descriptions,
  Empty,
  Input,
  Select,
  Space,
  Spin,
  Table,
  Tag,
  Typography,
} from "antd";
import { useTranslation } from "../../i18n";
import { getObjectWorkbench } from "../../api/objectWorkbench";
import type { WorkbenchKpi } from "../../types/objectWorkbench";
import type {
  BasisStatus,
  EvidenceLocator,
  InstanceQueryParams,
  InstanceRow,
  KnowledgeCandidate,
  KnowledgeRelation,
} from "../../types/objectKnowledge";
import { useObjectKnowledge } from "./useObjectKnowledge";

const { Text } = Typography;

export interface ObjectKnowledgePanelProps {
  code: string;
}

const BASIS_COLOR: Readonly<Record<BasisStatus, string>> = {
  VERIFIED: "green",
  EXPIRED: "orange",
  NOT_YET_EFFECTIVE: "blue",
  CONFLICT: "red",
  MISSING_BASIS: "gold",
  UNAVAILABLE: "default",
};

function splitKeys(raw: string): string[] {
  return raw
    .split(",")
    .map((item) => item.trim())
    .filter(Boolean);
}

function fmtQty(value: number | null | undefined): string {
  if (value === null || value === undefined) return "-";
  return new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 3 }).format(value);
}

function previewHref(documentKey: string | null, versionId: number | null): string | null {
  if (!documentKey) return null;
  const query = new URLSearchParams({ documentKey });
  if (versionId !== null) query.set("versionId", String(versionId));
  return `/preview?${query.toString()}`;
}

function LocatorView({ locator }: { locator: EvidenceLocator }) {
  const { t } = useTranslation();
  const items = [
    { key: "kind", label: t("objectWorkbench.objectKnowledge.evidence.kind"), children: locator.kind ?? "-" },
    { key: "page", label: t("objectWorkbench.objectKnowledge.evidence.page"), children: locator.page ?? "-" },
    { key: "bbox", label: t("objectWorkbench.objectKnowledge.evidence.bbox"), children: locator.bbox ? JSON.stringify(locator.bbox) : "-" },
    { key: "coord", label: t("objectWorkbench.objectKnowledge.evidence.coordSystem"), children: locator.coordSystem ?? "-" },
    { key: "sheet", label: t("objectWorkbench.objectKnowledge.evidence.sheet"), children: locator.sheet ?? "-" },
    { key: "range", label: t("objectWorkbench.objectKnowledge.evidence.cellRange"), children: locator.cellRange ?? "-" },
    { key: "image", label: t("objectWorkbench.objectKnowledge.evidence.imageHash"), children: locator.imageSha256 ? `${locator.imageSha256.slice(0, 12)}…` : "-" },
  ];
  return (
    <Descriptions size="small" column={1} bordered items={items} />
  );
}

export default function ObjectKnowledgePanel({ code }: ObjectKnowledgePanelProps) {
  const { t } = useTranslation();
  const hook = useObjectKnowledge(code);
  const [orgCodes, setOrgCodes] = useState("");
  const [supplierKeys, setSupplierKeys] = useState("");
  const [overdueOnly, setOverdueOnly] = useState(false);
  const [offset, setOffset] = useState(0);
  const [selectedRowKey, setSelectedRowKey] = useState<string | null>(null);
  const [kpis, setKpis] = useState<WorkbenchKpi[]>([]);
  const [metricCode, setMetricCode] = useState("");
  const [evidenceIdText, setEvidenceIdText] = useState("");

  // 切换对象 / 切换用户 ⇒ 清空筛选与选中行（不显示上一对象记录）。
  useEffect(() => {
    setOrgCodes("");
    setSupplierKeys("");
    setOverdueOnly(false);
    setOffset(0);
    setSelectedRowKey(null);
    setMetricCode("");
    setEvidenceIdText("");
  }, [code, hook.identityKey]);

  useEffect(() => {
    let alive = true;
    void getObjectWorkbench(code)
      .then((workbench) => {
        if (!alive) return;
        setKpis(workbench.kpis);
        setMetricCode(workbench.kpis[0]?.kpiCode ?? "");
      })
      .catch(() => {
        if (alive) setKpis([]);
      });
    return () => {
      alive = false;
    };
  }, [code]);

  const buildQuery = useCallback(
    (nextOffset: number): InstanceQueryParams => ({
      orgCodes: splitKeys(orgCodes),
      supplierKeys: splitKeys(supplierKeys),
      overdueOnly,
      offset: nextOffset,
      limit: 20,
    }),
    [orgCodes, supplierKeys, overdueOnly],
  );

  const applyFilters = useCallback(() => {
    setOffset(0);
    setSelectedRowKey(null);
    void hook.loadInstances(buildQuery(0));
  }, [buildQuery, hook]);

  const resetFilters = useCallback(() => {
    setOrgCodes("");
    setSupplierKeys("");
    setOverdueOnly(false);
    setOffset(0);
    setSelectedRowKey(null);
    void hook.loadInstances({ offset: 0, limit: 20 });
  }, [hook]);

  const goPage = useCallback(
    (nextOffset: number | null) => {
      if (nextOffset === null) return;
      setOffset(nextOffset);
      setSelectedRowKey(null);
      void hook.loadInstances(buildQuery(nextOffset));
    },
    [buildQuery, hook],
  );

  const runMetric = useCallback(() => {
    if (!metricCode) return;
    void hook.loadMetric(metricCode, buildQuery(0));
  }, [buildQuery, hook, metricCode]);

  const drillOverdue = useCallback(() => {
    setOverdueOnly(true);
    setOffset(0);
    setSelectedRowKey(null);
    void hook.loadInstances({ ...buildQuery(0), overdueOnly: true });
  }, [buildQuery, hook]);

  const locateEvidence = useCallback(() => {
    const parsed = Number.parseInt(evidenceIdText.trim(), 10);
    if (!Number.isFinite(parsed) || parsed <= 0) return;
    void hook.loadEvidence(parsed);
  }, [evidenceIdText, hook]);

  const instances = hook.instances;
  const selectedRow: InstanceRow | null = useMemo(
    () => instances?.rows.find((row) => row.rowKey === selectedRowKey) ?? null,
    [instances, selectedRowKey],
  );

  if (hook.notEnabled) {
    return (
      <Empty
        data-testid="ont04-disabled"
        description={t("objectWorkbench.objectKnowledge.disabled")}
      />
    );
  }

  const instanceColumns = [
    { title: t("objectWorkbench.objectKnowledge.col.org"), dataIndex: "orgCode" },
    { title: t("objectWorkbench.objectKnowledge.col.poNo"), dataIndex: "poNo" },
    { title: t("objectWorkbench.objectKnowledge.col.poLine"), dataIndex: "poLine" },
    {
      title: t("objectWorkbench.objectKnowledge.col.supplier"),
      dataIndex: "supplierCode",
      render: (value: string | null, row: InstanceRow) =>
        row.supplierHref ? (
          <a href={row.supplierHref} target="_blank" rel="noreferrer">
            {row.supplierName || value || "-"}
          </a>
        ) : (
          row.supplierName || value || "-"
        ),
    },
    {
      title: t("objectWorkbench.objectKnowledge.col.material"),
      dataIndex: "materialCode",
      render: (value: string | null, row: InstanceRow) => row.materialDesc || value || "-",
    },
    {
      title: t("objectWorkbench.objectKnowledge.col.openQty"),
      dataIndex: "openQty",
      render: (value: number | null) => fmtQty(value),
    },
    {
      title: t("objectWorkbench.objectKnowledge.col.expectedDate"),
      dataIndex: "expectedDate",
      render: (value: string | null) =>
        value ?? t("objectWorkbench.objectKnowledge.dateMissing"),
    },
    {
      title: t("objectWorkbench.objectKnowledge.col.overdueDays"),
      dataIndex: "overdueDays",
      render: (value: number | null, row: InstanceRow) =>
        row.isOverdue ? (
          <Tag color="red">{value ?? "-"}</Tag>
        ) : (
          value ?? "-"
        ),
    },
    { title: t("objectWorkbench.objectKnowledge.col.status"), dataIndex: "lineStatus" },
    {
      title: t("objectWorkbench.objectKnowledge.col.amount"),
      dataIndex: "amount",
      render: (value: number | null) => fmtQty(value),
    },
    {
      title: t("objectWorkbench.objectKnowledge.col.action"),
      key: "action",
      render: (_: unknown, row: InstanceRow) => (
        <Button
          size="small"
          aria-label={t("objectWorkbench.objectKnowledge.rowDetailLabel", {
            key: row.rowKey,
          })}
          onClick={() => setSelectedRowKey(row.rowKey)}
        >
          {t("objectWorkbench.objectKnowledge.rowDetail")}
        </Button>
      ),
    },
  ];

  const formalColumns = [
    {
      title: t("objectWorkbench.objectKnowledge.knowledge.document"),
      dataIndex: "documentName",
      render: (_: unknown, row: KnowledgeRelation) => (
        <Space direction="vertical" size={0}>
          <Text>{row.documentName || row.documentKey}</Text>
          <Text type="secondary" style={{ fontSize: 12 }}>
            {row.documentKey}
          </Text>
        </Space>
      ),
    },
    {
      title: t("objectWorkbench.objectKnowledge.knowledge.version"),
      dataIndex: "versionLabel",
      render: (_: unknown, row: KnowledgeRelation) => row.versionLabel ?? "-",
    },
    { title: t("objectWorkbench.objectKnowledge.knowledge.relationType"), dataIndex: "relationType" },
    {
      title: t("objectWorkbench.objectKnowledge.knowledge.appliesTo"),
      dataIndex: "appliesTo",
      render: (value: string[]) => value.join("；"),
    },
    {
      title: t("objectWorkbench.objectKnowledge.knowledge.basisStatus"),
      dataIndex: "basisStatus",
      render: (value: BasisStatus) => (
        <Tag color={BASIS_COLOR[value]}>{t(`objectWorkbench.objectKnowledge.basis.${value}`)}</Tag>
      ),
    },
    {
      title: t("objectWorkbench.objectKnowledge.knowledge.original"),
      key: "original",
      render: (_: unknown, row: KnowledgeRelation) => {
        const href = previewHref(row.documentKey, row.versionId);
        return href ? (
          <a href={href} target="_blank" rel="noreferrer">
            {t("objectWorkbench.objectKnowledge.knowledge.openPreview")}
          </a>
        ) : (
          "-"
        );
      },
    },
  ];

  const candidateColumns = [
    { title: t("objectWorkbench.objectKnowledge.knowledge.document"), dataIndex: "documentKey" },
    { title: t("objectWorkbench.objectKnowledge.knowledge.entityKey"), dataIndex: "entityKey" },
    { title: t("objectWorkbench.objectKnowledge.knowledge.relationType"), dataIndex: "relationType" },
    {
      title: t("objectWorkbench.objectKnowledge.knowledge.confidence"),
      dataIndex: "confidence",
      render: (value: number) => value.toFixed(2),
    },
    { title: t("objectWorkbench.objectKnowledge.knowledge.candidateStatus"), dataIndex: "status" },
    {
      title: t("objectWorkbench.objectKnowledge.knowledge.review"),
      key: "review",
      render: (_: unknown, row: KnowledgeCandidate) => (
        <a href={row.reviewHref} target="_blank" rel="noreferrer">
          {t("objectWorkbench.objectKnowledge.knowledge.openReview")}
        </a>
      ),
    },
  ];

  return (
    <Space
      direction="vertical"
      size={12}
      style={{ width: "100%" }}
      data-testid="ont04-knowledge-panel"
    >
      <Card
        size="small"
        title={t("objectWorkbench.objectKnowledge.instances.title")}
        data-testid="ont04-instance-card"
      >
        <Space wrap style={{ marginBottom: 8 }}>
          <Input
            allowClear
            style={{ width: 180 }}
            value={orgCodes}
            onChange={(event) => setOrgCodes(event.target.value)}
            placeholder={t("objectWorkbench.objectKnowledge.filters.orgPlaceholder")}
            aria-label={t("objectWorkbench.objectKnowledge.filters.org")}
          />
          <Input
            allowClear
            style={{ width: 200 }}
            value={supplierKeys}
            onChange={(event) => setSupplierKeys(event.target.value)}
            placeholder={t("objectWorkbench.objectKnowledge.filters.supplierPlaceholder")}
            aria-label={t("objectWorkbench.objectKnowledge.filters.supplier")}
          />
          <Button type={overdueOnly ? "primary" : "default"} onClick={() => setOverdueOnly((v) => !v)}>
            {t("objectWorkbench.objectKnowledge.filters.overdueOnly")}
          </Button>
          <Button type="primary" onClick={applyFilters}>
            {t("objectWorkbench.objectKnowledge.filters.apply")}
          </Button>
          <Button onClick={resetFilters}>
            {t("objectWorkbench.objectKnowledge.filters.reset")}
          </Button>
        </Space>

        {hook.instancesLoading ? <Spin /> : null}
        {hook.instancesError ? (
          <Alert type="error" showIcon message={hook.instancesError} />
        ) : null}
        {hook.instancesForbidden ? (
          <Alert
            type="error"
            showIcon
            data-testid="ont04-forbidden"
            message={t("objectWorkbench.objectKnowledge.instances.forbidden")}
          />
        ) : null}
        {instances?.state === "NO_BINDING" ? (
          <Alert
            type="info"
            showIcon
            data-testid="ont04-no-binding"
            message={t("objectWorkbench.objectKnowledge.instances.noBinding")}
          />
        ) : null}
        {instances?.state === "UNAVAILABLE" ? (
          <Alert
            type="warning"
            showIcon
            data-testid="ont04-unavailable"
            message={t("objectWorkbench.objectKnowledge.instances.unavailable", {
              reason: instances.reason ?? "-",
            })}
            description={instances.detail}
          />
        ) : null}
        {instances?.state === "EMPTY" ? (
          <Alert
            type="info"
            showIcon
            data-testid="ont04-empty"
            message={t("objectWorkbench.objectKnowledge.instances.empty")}
          />
        ) : null}

        {instances && !hook.instancesForbidden && instances.summary ? (
          <Space direction="vertical" style={{ width: "100%" }} size={8}>
            <Descriptions
              size="small"
              column={2}
              data-testid="ont04-instance-summary"
              items={[
                {
                  key: "overdue",
                  label: t("objectWorkbench.objectKnowledge.summary.overdue"),
                  children: `${instances.summary.overdueLines} / ${fmtQty(instances.summary.overdueQty)}`,
                },
                {
                  key: "normal",
                  label: t("objectWorkbench.objectKnowledge.summary.normal"),
                  children: `${instances.summary.normalOpenLines} / ${fmtQty(instances.summary.normalOpenQty)}`,
                },
                {
                  key: "open",
                  label: t("objectWorkbench.objectKnowledge.summary.open"),
                  children: `${instances.summary.openLines} / ${fmtQty(instances.summary.openQty)}`,
                },
                {
                  key: "missing",
                  label: t("objectWorkbench.objectKnowledge.summary.missingDate"),
                  children: instances.summary.missingDateLines,
                },
                {
                  key: "excluded",
                  label: t("objectWorkbench.objectKnowledge.summary.excluded"),
                  children: instances.summary.excludedRows,
                },
              ]}
            />
            {instances.excludedRows.length > 0 ? (
              <Alert
                type="warning"
                showIcon
                data-testid="ont04-excluded-rows"
                message={t("objectWorkbench.objectKnowledge.summary.excludedTitle", {
                  count: instances.excludedRows.length,
                })}
                description={instances.excludedRows
                  .map((row) => `${row.orgCode}:${row.poNo}-${row.poLine} (${fmtQty(row.openQty)})`)
                  .join("；")}
              />
            ) : null}
            <Table
              size="small"
              rowKey="rowKey"
              pagination={false}
              scroll={{ x: "max-content" }}
              columns={instanceColumns}
              dataSource={instances.rows}
            />
            <Space wrap>
              <Text type="secondary">
                {t("objectWorkbench.objectKnowledge.pagination.total", {
                  total: instances.total ?? 0,
                })}
              </Text>
              <Button
                size="small"
                disabled={offset <= 0}
                onClick={() => goPage(Math.max(0, offset - (instances.limit || 20)))}
              >
                {t("objectWorkbench.objectKnowledge.pagination.prev")}
              </Button>
              <Button
                size="small"
                disabled={!instances.resume || instances.resume.nextOffset === null}
                onClick={() => goPage(instances.resume?.nextOffset ?? null)}
              >
                {t("objectWorkbench.objectKnowledge.pagination.next")}
              </Button>
            </Space>
            {selectedRow ? (
              <Card size="small" title={t("objectWorkbench.objectKnowledge.rowDetailTitle")}>
                <Descriptions
                  size="small"
                  column={2}
                  items={[
                    { key: "key", label: "rowKey", children: selectedRow.rowKey },
                    { key: "org", label: t("objectWorkbench.objectKnowledge.col.org"), children: selectedRow.orgCode ?? "-" },
                    { key: "po", label: t("objectWorkbench.objectKnowledge.col.poNo"), children: `${selectedRow.poNo ?? "-"}-${selectedRow.poLine ?? "-"}` },
                    { key: "supplier", label: t("objectWorkbench.objectKnowledge.col.supplier"), children: selectedRow.supplierName || selectedRow.supplierCode || "-" },
                    { key: "ordered", label: t("objectWorkbench.objectKnowledge.row.ordered"), children: fmtQty(selectedRow.orderedQty) },
                    { key: "received", label: t("objectWorkbench.objectKnowledge.row.received"), children: fmtQty(selectedRow.receivedQty) },
                    { key: "open", label: t("objectWorkbench.objectKnowledge.col.openQty"), children: fmtQty(selectedRow.openQty) },
                    { key: "amount", label: t("objectWorkbench.objectKnowledge.col.amount"), children: fmtQty(selectedRow.amount) },
                  ]}
                />
              </Card>
            ) : null}
          </Space>
        ) : null}
      </Card>

      <Card
        size="small"
        title={t("objectWorkbench.objectKnowledge.metric.title")}
        data-testid="ont04-metric-card"
      >
        <Space wrap style={{ marginBottom: 8 }}>
          <Select
            style={{ minWidth: 220 }}
            value={metricCode || undefined}
            onChange={setMetricCode}
            placeholder={t("objectWorkbench.objectKnowledge.metric.select")}
            options={kpis.map((kpi) => ({
              value: kpi.kpiCode,
              label: `${kpi.kpiName}（${kpi.kpiCode}）`,
            }))}
            aria-label={t("objectWorkbench.objectKnowledge.metric.select")}
          />
          <Button type="primary" disabled={!metricCode} onClick={runMetric}>
            {t("objectWorkbench.objectKnowledge.metric.explain")}
          </Button>
        </Space>
        {hook.metricLoading ? <Spin /> : null}
        {hook.metricError ? <Alert type="error" showIcon message={hook.metricError} /> : null}
        {hook.metric ? (
          <Space direction="vertical" style={{ width: "100%" }} size={8}>
            {!hook.metric.c4.available ? (
              <Alert
                type="warning"
                showIcon
                data-testid="ont04-c4-blocked"
                message={t("objectWorkbench.objectKnowledge.metric.c4Unavailable", {
                  reason: hook.metric.c4.reason ?? "-",
                })}
              />
            ) : null}
            {hook.metric.metric ? (
              <Descriptions
                size="small"
                column={2}
                items={[
                  { key: "name", label: t("objectWorkbench.kpi.name"), children: hook.metric.metric.kpiName },
                  { key: "grain", label: t("objectWorkbench.kpi.grain"), children: hook.metric.metric.grain ?? "-" },
                  { key: "unit", label: t("objectWorkbench.kpi.unit"), children: hook.metric.metric.unit ?? "-" },
                  { key: "version", label: t("objectWorkbench.objectKnowledge.metric.semanticVersion"), children: hook.metric.semanticVersion ?? t("objectWorkbench.objectKnowledge.unknown") },
                  { key: "formula", label: t("objectWorkbench.kpi.formula"), children: hook.metric.metric.formula ?? "-" },
                  { key: "source", label: t("objectWorkbench.objectKnowledge.metric.source"), children: hook.metric.source },
                ]}
              />
            ) : null}
            {hook.metric.state === "UNAVAILABLE" ? (
              <Alert
                type="warning"
                showIcon
                message={t("objectWorkbench.objectKnowledge.instances.unavailable", {
                  reason: hook.metric.reason ?? "-",
                })}
              />
            ) : null}
            {hook.metric.summary ? (
              <Descriptions
                size="small"
                column={2}
                items={[
                  { key: "overdue", label: t("objectWorkbench.objectKnowledge.summary.overdue"), children: `${hook.metric.summary.overdueLines} / ${fmtQty(hook.metric.summary.overdueQty)}` },
                  { key: "normal", label: t("objectWorkbench.objectKnowledge.summary.normal"), children: `${hook.metric.summary.normalOpenLines} / ${fmtQty(hook.metric.summary.normalOpenQty)}` },
                  { key: "excluded", label: t("objectWorkbench.objectKnowledge.summary.excluded"), children: hook.metric.summary.excludedRows },
                ]}
              />
            ) : null}
            {hook.metric.excludedRows.length > 0 ? (
              <Alert
                type="warning"
                showIcon
                message={t("objectWorkbench.objectKnowledge.summary.excludedTitle", {
                  count: hook.metric.excludedRows.length,
                })}
                description={hook.metric.excludedRows
                  .map((row) => `${row.orgCode}:${row.poNo}-${row.poLine} (${fmtQty(row.openQty)})`)
                  .join("；")}
              />
            ) : null}
            {hook.metric.drilldownPath ? (
              <Button onClick={drillOverdue}>
                {t("objectWorkbench.objectKnowledge.metric.drillOverdue")}
              </Button>
            ) : null}
            {hook.metric.warnings.map((warning) => (
              <Text key={warning} type="secondary">
                {warning}
              </Text>
            ))}
          </Space>
        ) : null}
      </Card>

      <Card
        size="small"
        title={t("objectWorkbench.objectKnowledge.knowledge.title")}
        data-testid="ont04-knowledge-card"
        extra={
          <Button size="small" loading={hook.knowledgeLoading} onClick={() => void hook.loadKnowledge()}>
            {t("objectWorkbench.objectKnowledge.knowledge.load")}
          </Button>
        }
      >
        {hook.knowledgeError ? <Alert type="error" showIcon message={hook.knowledgeError} /> : null}
        {hook.knowledge?.state === "UNAVAILABLE" ? (
          <Alert
            type="warning"
            showIcon
            data-testid="ont04-knowledge-degraded"
            message={t("objectWorkbench.objectKnowledge.knowledge.degraded")}
            description={hook.knowledge.warnings.join("；")}
          />
        ) : null}
        {hook.knowledge && !hook.knowledge.degraded ? (
          <Space direction="vertical" style={{ width: "100%" }} size={8}>
            <Space wrap>
              <Tag color={BASIS_COLOR[hook.knowledge.basisState]}>
                {t(`objectWorkbench.objectKnowledge.basis.${hook.knowledge.basisState}`)}
              </Tag>
              <Text type="secondary">{hook.knowledge.coverageNote}</Text>
            </Space>
            {hook.knowledge.warnings.map((warning) => (
              <Alert key={warning} type="warning" showIcon message={warning} />
            ))}
            {hook.knowledge.conflicts.map((conflict) => (
              <Alert key={conflict} type="error" showIcon message={conflict} />
            ))}
            <Table
              size="small"
              rowKey="relationId"
              pagination={false}
              scroll={{ x: "max-content" }}
              columns={formalColumns}
              dataSource={hook.knowledge.formal}
            />
            {hook.knowledge.candidates.length > 0 ? (
              <Table
                size="small"
                rowKey="candidateId"
                pagination={false}
                scroll={{ x: "max-content" }}
                columns={candidateColumns}
                dataSource={hook.knowledge.candidates}
              />
            ) : null}
          </Space>
        ) : null}
        {hook.knowledge && hook.knowledge.verifiableFacts.length > 0 ? (
          <Descriptions
            style={{ marginTop: 8 }}
            size="small"
            column={1}
            title={t("objectWorkbench.objectKnowledge.knowledge.facts")}
            items={hook.knowledge.verifiableFacts.map((fact, index) => ({
              key: `${fact.kind}-${index}`,
              label: fact.label,
              children: fact.value ?? "-",
            }))}
          />
        ) : null}
      </Card>

      <Card
        size="small"
        title={t("objectWorkbench.objectKnowledge.evidence.title")}
        data-testid="ont04-evidence-card"
      >
        <Space wrap style={{ marginBottom: 8 }}>
          <Input
            allowClear
            style={{ width: 160 }}
            value={evidenceIdText}
            onChange={(event) => setEvidenceIdText(event.target.value)}
            onPressEnter={locateEvidence}
            placeholder={t("objectWorkbench.objectKnowledge.evidence.idPlaceholder")}
            aria-label={t("objectWorkbench.objectKnowledge.evidence.idPlaceholder")}
          />
          <Button type="primary" loading={hook.evidenceLoading} onClick={locateEvidence}>
            {t("objectWorkbench.objectKnowledge.evidence.locate")}
          </Button>
          <Button onClick={hook.clearEvidence}>
            {t("objectWorkbench.objectKnowledge.filters.reset")}
          </Button>
        </Space>
        {hook.evidenceError ? <Alert type="error" showIcon message={hook.evidenceError} /> : null}
        {hook.evidenceForbidden ? (
          <Alert
            type="error"
            showIcon
            data-testid="ont04-evidence-forbidden"
            message={t("objectWorkbench.objectKnowledge.evidence.forbidden")}
          />
        ) : null}
        {hook.evidence ? (
          <Space direction="vertical" style={{ width: "100%" }} size={8}>
            <Descriptions
              size="small"
              column={2}
              items={[
                { key: "status", label: t("objectWorkbench.objectKnowledge.evidence.status"), children: hook.evidence.status },
                { key: "reason", label: t("objectWorkbench.objectKnowledge.evidence.reason"), children: hook.evidence.reason },
                { key: "doc", label: t("objectWorkbench.objectKnowledge.evidence.document"), children: hook.evidence.documentKey ?? "-" },
                { key: "version", label: t("objectWorkbench.objectKnowledge.knowledge.version"), children: hook.evidence.versionId ?? "-" },
              ]}
            />
            {hook.evidence.status !== "resolved" ? (
              <Alert
                type="warning"
                showIcon
                message={t("objectWorkbench.objectKnowledge.evidence.notResolved")}
              />
            ) : null}
            {hook.evidence.locator ? <LocatorView locator={hook.evidence.locator} /> : null}
            {hook.evidence.status === "resolved" ? (
              (() => {
                const href = previewHref(hook.evidence.documentKey, hook.evidence.versionId);
                return href ? (
                  <a href={href} target="_blank" rel="noreferrer">
                    {t("objectWorkbench.objectKnowledge.evidence.openOriginal")}
                  </a>
                ) : null;
              })()
            ) : null}
            <Text type="secondary">
              {t("objectWorkbench.objectKnowledge.evidence.recheckHint")}
            </Text>
          </Space>
        ) : null}
      </Card>
    </Space>
  );
}
