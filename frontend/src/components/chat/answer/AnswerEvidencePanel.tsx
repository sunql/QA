/** 回答卡片的证据区（CHAT-01 · V1.5.1 A 线）：**制度条款与数据来源分开**。
 *
 * 两条规则：
 *
 * 1. **分开呈现**：制度条款（原文/条款）与数据来源（数据集 / 表 / 口径版本）是
 *    两类东西，混在一段文字里会让人以为「数字有制度依据」。本组件分两块渲染。
 * 2. **撤权后不泄露**：卡片上只展示引用的**标识**（文档名、版本、位置），**不**
 *    内联引用正文；点「打开」时重新向服务端取，取不到（失权 / 超时 / 失败）就只
 *    显示状态，**不显示任何摘要**。
 *
 *    ⇒ C05「失权无摘要泄露」与 C09「图表及抽屉不暴露已撤内容」由这一条保证。
 */

import { useState } from "react";
import { Alert, Button, Empty, List, Space, Tag, Typography } from "antd";
import { useTranslation } from "../../../i18n";
import { AnswerStatusBanner } from "./AnswerStatusBanner";
import type { AnswerEvidence, AnswerEvidenceState } from "../../../types/answerCard";

const { Text } = Typography;

/** 打开引用的结果：带 content = 授权成功后取回的正文；void = 已在新窗口打开。 */
export type EvidenceOpenResult = { content?: string | null } | void;

export interface AnswerEvidencePanelProps {
  evidence: AnswerEvidence[];
  evidenceState: AnswerEvidenceState;
  /** 打开引用（重新鉴权）。失败时抛错，本组件按状态分类展示。 */
  onOpen?: (item: AnswerEvidence) => Promise<EvidenceOpenResult | void>;
}

type OpenState = "idle" | "opening" | "forbidden" | "timeout" | "error";

/** 打开失败 ⇒ 分类（403 失权 / 408·504 超时 / 其它失败）。 */
export function classifyEvidenceError(error: unknown): OpenState {
  const status = (error as { status?: unknown } | null)?.status;
  if (status === 403 || status === 401) return "forbidden";
  if (status === 408 || status === 504) return "timeout";
  return "error";
}

export function AnswerEvidencePanel({
  evidence,
  evidenceState,
  onOpen,
}: AnswerEvidencePanelProps) {
  const { t } = useTranslation();
  const [openStates, setOpenStates] = useState<Record<string, OpenState>>({});
  const [opened, setOpened] = useState<Record<string, string>>({});

  const policy = evidence.filter((item) => item.kind === "policy");
  const dataSources = evidence.filter((item) => item.kind === "data");

  const handleOpen = async (item: AnswerEvidence): Promise<void> => {
    if (!onOpen) return;
    setOpenStates((prev) => ({ ...prev, [item.id]: "opening" }));
    try {
      const result = await onOpen(item);
      const content = (result as { content?: string | null } | void)?.content;
      setOpened((prev) => (content ? { ...prev, [item.id]: content } : prev));
      setOpenStates((prev) => ({ ...prev, [item.id]: "idle" }));
    } catch (error) {
      setOpenStates((prev) => ({ ...prev, [item.id]: classifyEvidenceError(error) }));
    }
  };

  if (evidenceState !== "PRESENT" && evidence.length === 0) {
    return (
      <div data-testid="answer-evidence">
        {evidenceState === "LOADING" ? (
          <AnswerStatusBanner kind="loading" />
        ) : evidenceState === "TIMEOUT" ? (
          <AnswerStatusBanner kind="timeout" />
        ) : evidenceState === "FORBIDDEN" ? (
          <AnswerStatusBanner kind="forbidden" />
        ) : evidenceState === "INTERRUPTED" ? (
          <AnswerStatusBanner kind="interrupted" />
        ) : (
          <Alert
            type="info"
            showIcon
            data-testid="answer-evidence-missing"
            message={t("answerCard.evidence.missing")}
          />
        )}
      </div>
    );
  }

  const renderItem = (item: AnswerEvidence) => {
    const state = openStates[item.id] ?? "idle";
    return (
      <List.Item
        key={item.id}
        data-testid={`answer-evidence-item-${item.kind}`}
        actions={
          onOpen && item.kind === "policy"
            ? [
                <Button
                  key="open"
                  size="small"
                  type="link"
                  loading={state === "opening"}
                  onClick={() => void handleOpen(item)}
                >
                  {t("answerCard.evidence.open")}
                </Button>,
              ]
            : undefined
        }
      >
        <List.Item.Meta
          title={
            <Space size={4} wrap>
              <span>{item.title}</span>
              {item.versionId !== null && item.versionId !== undefined ? (
                <Tag data-testid="answer-evidence-version">
                  {t("answerCard.evidence.version", { versionId: item.versionId })}
                </Tag>
              ) : (
                <Tag color="warning" data-testid="answer-evidence-version-unknown">
                  {t("answerCard.evidence.versionUnknown")}
                </Tag>
              )}
            </Space>
          }
          description={
            <>
              {item.locator ? (
                <Text type="secondary" style={{ fontSize: 12 }}>
                  {item.locator}
                </Text>
              ) : null}
              {item.detail && item.kind === "data" ? (
                <div style={{ fontSize: 12 }}>{item.detail}</div>
              ) : null}
              {state === "forbidden" ? (
                <div data-testid="answer-evidence-forbidden" style={{ fontSize: 12 }}>
                  {t("answerCard.evidence.forbidden")}
                </div>
              ) : null}
              {state === "timeout" ? (
                <div data-testid="answer-evidence-timeout" style={{ fontSize: 12 }}>
                  {t("answerCard.evidence.timeout")}
                </div>
              ) : null}
              {state === "error" ? (
                <div data-testid="answer-evidence-error" style={{ fontSize: 12 }}>
                  {t("answerCard.evidence.error")}
                </div>
              ) : null}
              {opened[item.id] ? (
                <div data-testid="answer-evidence-content" style={{ fontSize: 13, marginTop: 4 }}>
                  {opened[item.id]}
                </div>
              ) : null}
            </>
          }
        />
      </List.Item>
    );
  };

  return (
    <div data-testid="answer-evidence">
      <div data-testid="answer-evidence-policy">
        <Text strong>{t("answerCard.evidence.policyTitle")}</Text>
        {policy.length === 0 ? (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description={t("answerCard.evidence.none")}
          />
        ) : (
          <List size="small" dataSource={policy} renderItem={renderItem} />
        )}
      </div>
      <div data-testid="answer-evidence-data" style={{ marginTop: 8 }}>
        <Text strong>{t("answerCard.evidence.dataTitle")}</Text>
        {dataSources.length === 0 ? (
          <Empty
            image={Empty.PRESENTED_IMAGE_SIMPLE}
            description={t("answerCard.evidence.none")}
          />
        ) : (
          <List size="small" dataSource={dataSources} renderItem={renderItem} />
        )}
      </div>
    </div>
  );
}
