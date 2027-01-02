/** 本体发现（发现源 → 快照 → 运行 → 评审 → AI 建模）工作台。 */
import { Tabs } from "antd";
import { useTranslation } from "../i18n";
import PageHeader from "../components/layout/PageHeader";
import SourcesPanel from "./discovery/SourcesPanel";
import RunsPanel from "./discovery/RunsPanel";
import ModelingPanel from "./discovery/ModelingPanel";
import DiscoveryReviewPage from "./DiscoveryReviewPage";

export default function OntologyDiscoveryPage() {
  const { t } = useTranslation();

  return (
    <div>
      <PageHeader title={t("discoveryAdmin.title")} />
      <Tabs
        items={[
          { key: "sources", label: t("discoveryAdmin.tabSources"), children: <SourcesPanel /> },
          { key: "runs", label: t("discoveryAdmin.tabRuns"), children: <RunsPanel /> },
          { key: "review", label: t("discoveryAdmin.tabReview"), children: <DiscoveryReviewPage /> },
          // ONT-08 · AI 辅助本体建模（候选溯源 + 逐条处置）。接受只生成草稿。
          { key: "modeling", label: t("ontologyModeling.tabTitle"), children: <ModelingPanel /> },
        ]}
      />
    </div>
  );
}
