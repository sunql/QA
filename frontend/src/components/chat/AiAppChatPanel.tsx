/** APP-02 · 应用模式输入面板（不显示通用数据源与模型覆盖项）。
 *
 * 应用模式不受通用 `datasourceId` 必填校验阻断：这里只提交问题，
 * sessionId / filters / parameters 由应用调度层按契约提交。
 */

import { useState } from "react";
import { Button, Input, Typography } from "antd";
import { SendOutlined } from "@ant-design/icons";

import { useTranslation } from "../../i18n";

const { Text } = Typography;

interface AiAppChatPanelProps {
  loading: boolean;
  disabled?: boolean;
  onSend: (question: string) => void;
}

export default function AiAppChatPanel({
  loading,
  disabled = false,
  onSend,
}: AiAppChatPanelProps): JSX.Element {
  const { t } = useTranslation();
  const [question, setQuestion] = useState("");

  const handleSend = (): void => {
    const trimmed = question.trim();
    if (!trimmed || loading || disabled) return;
    onSend(trimmed);
    setQuestion("");
  };

  return (
    <div style={{ borderTop: "1px solid #f0f0f0", padding: 12 }}>
      <div style={{ marginBottom: 8 }}>
        <Text type="secondary" style={{ fontSize: 12 }}>
          {t("aiApp.inputPlaceholder")}
        </Text>
      </div>
      <div style={{ display: "flex", gap: 8 }}>
        <Input.TextArea
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          placeholder={t("aiApp.inputPlaceholder")}
          aria-label={t("aiApp.inputPlaceholder")}
          style={{ flex: 1 }}
          autoSize={{ minRows: 2, maxRows: 6 }}
          onPressEnter={(e) => {
            if (!e.shiftKey) {
              e.preventDefault();
              handleSend();
            }
          }}
        />
        <Button
          type="primary"
          icon={<SendOutlined />}
          loading={loading}
          disabled={disabled}
          onClick={handleSend}
          style={{ flexShrink: 0 }}
          data-testid="ai-app-send"
        >
          {t("aiApp.send")}
        </Button>
      </div>
    </div>
  );
}
