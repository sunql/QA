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
  Alert,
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
import { DraftManagementTab } from "../components/ontology/drafts/DraftManagementTab";
import { useAuthStore } from "../stores/authStore";
import { useDataPerspective } from "./data-perspective/DataPerspectiveContext";
import PerspectiveSwitcher from "./data-perspective/PerspectiveSwitcher";
import {
  ontologyTabsForPerspective,
  resolveOntologyTabParam,
} from "./data-perspective/dataPerspective";
import { hasOpenDialog } from "./data-perspective/dialogDirty";

const { Title } = Typography;

const ENTITY_TYPE_COLOR: Record<OntologySearchHit["type"], string> = {
  class: "blue",
  property: "cyan",
  metric: "purple",
};

export default function OntologyPage() {
  const { t } = useTranslation();
  const { perspective } = useDataPerspective();
  const user = useAuthStore((s) => s.user);
  const isAdmin = (user?.roles ?? []).includes("admin");
  const visibleTabKeys = ontologyTabsForPerspective(perspective);
  const readOnlyBusiness = perspective === "business" && !isAdmin;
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
  // 页签受控（?tab=）：默认仍是 class；drafts = 「草稿管理」（C5 · ONT-10）。
  const tabParam = searchParams.get("tab");
  const activeTab = resolveOntologyTabParam(tabParam, perspective);
  const draftKeyParam = searchParams.get("draftKey");
  const setActiveTab = useCallback(
    (key: string) => {
      setSearchParams((prev) => {
        const next = new URLSearchParams(prev);
        if (key === "class") next.delete("tab");
        else next.set("tab", key);
        // 离开草稿页签时清掉 draftKey，避免 URL 残留无意义参数
        if (key !== "drafts") next.delete("draftKey");
        return next;
      });
    },
    [setSearchParams],
  );
  const setDraftKeyParam = useCallback(
    (draftKey: string | null) => {
      setSearchParams((prev) => {
        const next = new URLSearchParams(prev);
        if (draftKey == null) next.delete("draftKey");
        else next.set("draftKey", draftKey);
        return next;
      });
    },
    [setSearchParams],
  );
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

  const guardBusinessTab = (node: JSX.Element): JSX.Element =>
    readOnlyBusiness ? (
      <fieldset
        disabled
        data-testid="nav05-business-readonly"
        style={{ border: 0, margin: 0, padding: 0, minWidth: 0 }}
      >
        {node}
      </fieldset>
    ) : (
      node
    );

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
          {perspective === "business"
            ? t("nav05.ontology.businessTitle")
            : t("pages.ontology")}
        </Title>
        <Space>
          <PerspectiveSwitcher isDirty={hasOpenDialog} />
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
      {readOnlyBusiness ? (
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 12 }}
          message={t("nav05.ontology.businessReadOnlyTitle")}
          description={t("nav05.ontology.businessReadOnlyDesc")}
        />
      ) : null}
      {perspective === "business" ? (
        <div style={{ marginBottom: 12, opacity: 0.8 }}>
          {t("nav05.ontology.businessTabHint")}
        </div>
      ) : null}
      <Tabs
        activeKey={activeTab}
        onChange={setActiveTab}
        items={([
          {
            key: "class",
            label: t("forms.ontology.tabs.classes"),
            children: guardBusinessTab(
              <ClassTab
                classes={classes}
                refreshClasses={loadClasses}
                includeExpired={includeExpired}
                // 类详情深链：?classId=<id> 直达（服务端仍做读侧 ACL 复核）
                detailClassId={detailClassId ? Number(detailClassId) : null}
                onDetailChange={setDetailClassId}
              />,
            ),
          },
          {
            key: "property",
            label: t("forms.ontology.tabs.properties"),
            children: guardBusinessTab(
              <PropertyTab classes={classes} refreshClasses={loadClasses} />,
            ),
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
            children: guardBusinessTab(
              <SemanticRelationTab classes={classes} />,
            ),
          },
          {
            // ONT-07 · 多视图画布（列表 / 卡片 / 层级树 / 画布 + 影响预览 +
            // 草稿入口）：四个视图共用**同一把 objectKey**。
            key: "canvas",
            label: t("forms.ontology.tabs.canvas"),
            children: <CanvasTab />,
          },
          {
            // ONT-10 · 草稿管理（C5）：统一列表 / 详情 / 审批 / 显式发布 /
            // 投影与单目标重放。定位协议：?tab=drafts&draftKey=<编码键>。
            key: "drafts",
            label: t("forms.ontology.tabs.drafts"),
            children: (
              <DraftManagementTab
                isAdmin={isAdmin}
                draftKey={draftKeyParam}
                onDraftKeyChange={setDraftKeyParam}
              />
            ),
          },
        ] as { key: string; label: string; children: JSX.Element }[]).filter((item) =>
          visibleTabKeys.includes(item.key),
        )}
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
