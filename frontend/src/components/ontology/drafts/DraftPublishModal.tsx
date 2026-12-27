/** 草稿管理 · 显式发布确认框（V1.5.2 C5 · ONT-10）。
 *
 * 确认前列出：草稿键、创建时基线、变更数量、版本号输入、预检问题、影响与风险；
 * - 版本号 1～32 字符（前端先校验并禁用不合法提交）；
 * - 一次只提交一次 publish（busy 期间按钮不可重复点）；
 * - 发布结果未确认时不自动重发：只提供「刷新状态」与「取消」。
 */

import { useEffect, useState } from "react";
import { Alert, Button, Descriptions, Input, Modal, Space, Typography } from "antd";
import { useTranslation } from "../../../i18n";
import type {
  DraftPreflightResult,
  KnowledgeDraftGroup,
} from "../../../api/knowledgeDrafts";
import { DraftPreflightPanel } from "./DraftChangesPanel";
import type { DraftErrorInfo } from "./draftLabels";

const { Text } = Typography;

export interface DraftPublishModalProps {
  open: boolean;
  draft: KnowledgeDraftGroup | null;
  preflight: DraftPreflightResult | null;
  preflightLoading: boolean;
  preflightError: string;
  busy: boolean;
  errorInfo: DraftErrorInfo | null;
  /** 结果未确认：剩余可手动刷新次数（null = 非未知态）。 */
  unknownLeft: number | null;
  onCancel: () => void;
  onRefreshStatus: () => void;
  onSubmit: (version: string) => void;
}

export function DraftPublishModal({
  open,
  draft,
  preflight,
  preflightLoading,
  preflightError,
  busy,
  errorInfo,
  unknownLeft,
  onCancel,
  onRefreshStatus,
  onSubmit,
}: DraftPublishModalProps): JSX.Element {
  const { t } = useTranslation();
  const [version, setVersion] = useState("");

  useEffect(() => {
    if (open) setVersion("");
  }, [open, draft?.draftKey]);

  const trimmed = version.trim();
  const versionValid = trimmed.length >= 1 && trimmed.length <= 32;
  const locked = busy || errorInfo !== null || unknownLeft !== null;
  const canSubmit = versionValid && !locked;

  return (
    <Modal
      title={t("ontologyDrafts.detail.publishTitle")}
      open={open}
      onCancel={onCancel}
      width={720}
      destroyOnHidden
      footer={
        <Space>
          <Button onClick={onCancel} disabled={busy}>
            {t("common.cancel")}
          </Button>
          {unknownLeft !== null ? (
            <Button
              type="primary"
              data-testid="draft-publish-refresh-status"
              disabled={busy || unknownLeft <= 0}
              loading={busy}
              onClick={onRefreshStatus}
            >
              {t("ontologyDrafts.actions.refreshStatus")}
            </Button>
          ) : (
            <Button
              type="primary"
              data-testid="draft-publish-submit"
              loading={busy}
              disabled={!canSubmit}
              title={
                !versionValid
                  ? t("ontologyDrafts.detail.publishVersionRequired")
                  : locked
                    ? t("ontologyDrafts.detail.publishFailed")
                    : undefined
              }
              onClick={() => {
                if (!canSubmit) return;
                onSubmit(trimmed);
              }}
            >
              {busy
                ? t("ontologyDrafts.detail.publishSubmitting")
                : t("ontologyDrafts.detail.publishSubmit")}
            </Button>
          )}
        </Space>
      }
    >
      <Space direction="vertical" size={10} style={{ width: "100%" }}>
        <Alert
          type="warning"
          showIcon
          message={t("ontologyDrafts.detail.publishWarning")}
          description={t("ontologyDrafts.detail.publishBaseWarn")}
        />
        <Descriptions size="small" column={1} bordered>
          <Descriptions.Item label={t("ontologyDrafts.detail.draftKeyLabel")}>
            <Text code>{draft?.draftKey ?? "-"}</Text>
          </Descriptions.Item>
          <Descriptions.Item label={t("ontologyDrafts.detail.baseRelease")}>
            {draft?.baseReleaseId != null
              ? `#${draft.baseReleaseId}`
              : t("ontologyDrafts.detail.releaseNotRecorded")}
          </Descriptions.Item>
          <Descriptions.Item label={t("ontologyDrafts.detail.changeCount")}>
            {draft?.items.length ?? 0}
          </Descriptions.Item>
        </Descriptions>
        <div>
          <Text strong>{t("ontologyDrafts.detail.publishVersion")}</Text>
          <Input
            data-testid="draft-publish-version"
            style={{ marginTop: 4 }}
            value={version}
            maxLength={32}
            placeholder={t("ontologyDrafts.detail.publishVersionPlaceholder")}
            disabled={locked}
            onChange={(event) => setVersion(event.target.value)}
          />
          <Text type="secondary" style={{ fontSize: 12 }}>
            {t("ontologyDrafts.detail.publishVersionHint")}
          </Text>
        </div>
        <div>
          <Text strong>{t("ontologyDrafts.detail.publishImpactNote")}</Text>
        </div>
        <div>
          <Text strong>{t("ontologyDrafts.detail.publishPreflightTitle")}</Text>
          <div style={{ marginTop: 6 }}>
            <DraftPreflightPanel
              result={preflight}
              loading={preflightLoading}
              error={preflightError}
            />
          </div>
        </div>
        {errorInfo ? (
          <Alert
            type="error"
            showIcon
            data-testid="draft-publish-error"
            message={`${t("ontologyDrafts.detail.publishFailed")}：${errorInfo.message}`}
            description={
              <details>
                <summary>{t("ontologyDrafts.errors.rawDetail")}</summary>
                <Text code>
                  HTTP {errorInfo.status || "-"} · {errorInfo.code || "-"}
                  {errorInfo.field ? ` · field=${errorInfo.field}` : ""}
                </Text>
              </details>
            }
          />
        ) : null}
        {unknownLeft !== null ? (
          <Alert
            type="warning"
            showIcon
            data-testid="draft-publish-unknown"
            message={t("ontologyDrafts.detail.publishUnknown", {
              left: unknownLeft,
            })}
            description={
              unknownLeft <= 0
                ? t("ontologyDrafts.detail.publishPollExhausted")
                : t("ontologyDrafts.detail.publishPolling")
            }
          />
        ) : null}
      </Space>
    </Modal>
  );
}
