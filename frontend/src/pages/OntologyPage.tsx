import { useEffect, useState, useCallback } from "react";
import { useSearchParams } from "react-router-dom";
import {
  Tabs,
  Modal,
  Input,
  Tag,
  Table,
  Tooltip,
  Typography,
  Button,
  Space,
  Switch,
} from "antd";
import { SearchOutlined, ThunderboltOutlined, UploadOutlined } from "@ant-design/icons";
import { listClasses, searchOntology } from "../api/ontology";
import type { OntologyClass, OntologySearchHit } from "../types/ontology";
import { useTranslation } from "../i18n";
import ClassTab from "../components/ontology/ClassTab";
import PropertyTab from "../components/ontology/PropertyTab";
import MetricTab from "../components/ontology/MetricTab";
import JoinTab from "../components/ontology/JoinTab";
import SemanticRelationTab from "../components/ontology/SemanticRelationTab";
import BatchRelationModal from "../components/ontology/BatchRelationModal";
import CanvasTab from "../components/ontology/CanvasTab";
import OntologyImportModal from "../components/ontology/OntologyImportModal";

const { Title } = Typography;

const ENTITY_TYPE_COLOR: Record<OntologySearchHit["type"], string> = {
  class: "blue",
  property: "cyan",
  metric: "purple",
};

export default function OntologyPage() {
  const { t } = useTranslation();
  const [classes, setClasses] = useState<OntologyClass[]>([]);
  const [searching, setSearching] = useState(false);
  const [searchResults, setSearchResults] = useState<OntologySearchHit[]>([]);
  const [searchModalOpen, setSearchModalOpen] = useState(false);
  const [batchModalOpen, setBatchModalOpen] = useState(false);
  const [importModalOpen, setImportModalOpen] = useState(false);
  // fix-class-tombstone-restore：ClassTab 内部按此开关决定是否列出墓碑类；
  // `classes`（供其他 Tab 作为父类/外键下拉源）保持「仅活类」，不影响其他 Tab。
  const [includeExpired, setIncludeExpired] = useState(false);
  // 类详情深链（计划 §3.1「标题进入类详情」+ ONT-01「详情直接访问复核」）：
  // URL 上的 ?classId=<id> ⇒ 打开该类的详情抽屉；关抽屉即移除参数。
  const [searchParams, setSearchParams] = useSearchParams();
  const detailClassId = searchParams.get("classId");
  const setDetailClassId = useCallback(
    (classId: number | null) => {
      setSearchParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          if (classId == null) next.delete("classId");
          else next.set("classId", String(classId));
          return next;
        },
        { replace: true },
      );
    },
    [setSearchParams],
  );

  const loadClasses = useCallback(async () => {
    try {
      setClasses(await listClasses());
    } catch {
      // 错误已由拦截器提示
    }
  }, []);

  useEffect(() => {
    void loadClasses();
  }, [loadClasses]);

  const handleSearch = async (q: string) => {
    const query = q.trim();
    if (!query) return;
    setSearching(true);
    try {
      const hits = await searchOntology(query, { topK: 15 });
      setSearchResults(hits);
      setSearchModalOpen(true);
    } catch {
      // 错误已由拦截器提示
    } finally {
      setSearching(false);
    }
  };

  const searchColumns = [
    {
      title: t("forms.ontology.searchColumns.type"),
      dataIndex: "type",
      width: 80,
      render: (tp: OntologySearchHit["type"]) => (
        <Tag color={ENTITY_TYPE_COLOR[tp]}>{t(`enums.entityType.${tp}`)}</Tag>
      ),
    },
    { title: t("forms.ontology.searchColumns.name"), dataIndex: "name" },
    {
      title: t("forms.ontology.searchColumns.alias"),
      dataIndex: "alias",
      render: (v: string | null) => v ?? t("common.dash"),
    },
    {
      title: t("forms.ontology.searchColumns.description"),
      dataIndex: "description",
      width: 280,
      ellipsis: { showTitle: false },
      render: (v: string | null) =>
        v ? (
          <Tooltip placement="topLeft" title={v}>
            {v}
          </Tooltip>
        ) : (
          t("common.dash")
        ),
    },
    {
      title: t("forms.ontology.searchColumns.score"),
      dataIndex: "score",
      width: 90,
      render: (s: number) => <span style={{ fontSize: 12 }}>{(s * 100).toFixed(0)}%</span>,
    },
  ];

  return (
    <div style={{ padding: "0 24px" }}>
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          marginBottom: 16,
        }}
      >
        <Title level={4} style={{ margin: 0 }}>
          {t("pages.ontology")}
        </Title>
        <Space>
          <Space size="small">
            <Switch
              checked={includeExpired}
              onChange={setIncludeExpired}
              aria-label={t("forms.ontology.showDeleted")}
            />
            <span>{t("forms.ontology.showDeleted")}</span>
          </Space>
          <Button icon={<ThunderboltOutlined />} onClick={() => setBatchModalOpen(true)}>
            {t("forms.ontology.batchRelations.button")}
          </Button>
          <Button icon={<UploadOutlined />} onClick={() => setImportModalOpen(true)}>
            {t("forms.ontology.import.button")}
          </Button>
          <Input.Search
            placeholder={t("forms.ontology.semanticSearchPlaceholder")}
            enterButton={
              <span>
                <SearchOutlined /> {t("semanticSearchButton")}
              </span>
            }
            style={{ width: 340 }}
            loading={searching}
            onSearch={(q) => void handleSearch(q)}
            allowClear
          />
        </Space>
      </div>
      <Tabs
        defaultActiveKey="class"
        items={[
          {
            key: "class",
            label: t("forms.ontology.tabs.classes"),
            children: (
              <ClassTab
                classes={classes}
                refreshClasses={loadClasses}
                includeExpired={includeExpired}
                // 类详情深链：?classId=<id> 直达（服务端仍做读侧 ACL 复核）
                detailClassId={detailClassId ? Number(detailClassId) : null}
                onDetailChange={setDetailClassId}
              />
            ),
          },
          {
            key: "property",
            label: t("forms.ontology.tabs.properties"),
            children: <PropertyTab classes={classes} refreshClasses={loadClasses} />,
          },
          {
            key: "metric",
            label: t("forms.ontology.tabs.metrics"),
            children: <MetricTab classes={classes} />,
          },
          {
            key: "join",
            label: t("forms.ontology.tabs.joins"),
            children: <JoinTab classes={classes} />,
          },
          {
            key: "semanticRelation",
            label: t("forms.ontology.tabs.semanticRelations"),
            children: <SemanticRelationTab classes={classes} />,
          },
          {
            // ONT-07 · 多视图画布（列表 / 卡片 / 层级树 / 画布 + 影响预览 +
            // 草稿入口）：四个视图共用**同一把 objectKey**。
            key: "canvas",
            label: t("forms.ontology.tabs.canvas"),
            children: <CanvasTab />,
          },
        ]}
      />
      <Modal
        title={t("forms.ontology.semanticResultsCardTitle")}
        open={searchModalOpen}
        onCancel={() => setSearchModalOpen(false)}
        footer={null}
        width={760}
        destroyOnHidden
      >
        {searchResults.length === 0 ? (
          <div style={{ color: "#999", textAlign: "center", padding: 24 }}>
            {t("pages.searchEmpty")}
          </div>
        ) : (
          <Table
            rowKey={(r) => `${r.type}-${r.id}`}
            size="small"
            dataSource={searchResults}
            columns={searchColumns}
            pagination={{ pageSize: 10 }}
          />
        )}
      </Modal>
      <BatchRelationModal
        open={batchModalOpen}
        onClose={() => setBatchModalOpen(false)}
      />
      <OntologyImportModal
        open={importModalOpen}
        onClose={() => setImportModalOpen(false)}
      />
    </div>
  );
}
