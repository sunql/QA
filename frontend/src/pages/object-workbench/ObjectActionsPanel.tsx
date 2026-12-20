/**
 * 对象工作台的「规则 / 函数 / 动作」面板（ONT-05 · V1.4 · T03 配置面）。
 *
 * - 分 RULE / FUNCTION / ACTION 三类展示：版本、参数来源（handlerRef +
 *   allowedFields）、允许角色、状态、禁用原因；历史能力与禁用原因保留可查。
 * - 保存绑定时**只能选择已注册且启用**的能力，客户端先校验角色（类型 / 长度 /
 *   拒绝脚本 / URL / 动态导入），并带上 expectedRevision；409 ⇒ 提示刷新。
 * - 真实授权与执行入口在服务端（本面板只配置绑定，不执行动作）。
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Alert, Button, Empty, Space, Table, Tag } from "antd";
import { useTranslation } from "../../i18n";
import {
  actionErrorStatus,
  getOntologyActionsView,
  isActionTimeout,
  saveOntologyBinding,
} from "../../api/ontologyActions";
import type {
  ActionBinding,
  ActionCapability,
  ActionKind,
  CapabilitiesView,
} from "../../types/ontologyActions";

export interface ObjectActionsPanelProps {
  code: string;
}

const KINDS: ActionKind[] = ["RULE", "FUNCTION", "ACTION"];
const ROLE_PATTERN = /^[A-Za-z0-9_:-]{1,64}$/;
const FORBIDDEN_TOKENS = [
  "<script",
  "javascript:",
  "http://",
  "https://",
  "__import__",
  "eval(",
  "exec(",
  "import(",
];

export function hasForbiddenBindingToken(value: string): boolean {
  const lowered = value.toLowerCase();
  return FORBIDDEN_TOKENS.some((token) => lowered.includes(token));
}

export function parseAndValidateRoles(
  rolesText: string,
): { roles: string[]; error: "empty" | "invalid" | "forbidden" | null } {
  if (hasForbiddenBindingToken(rolesText)) {
    return { roles: [], error: "forbidden" };
  }
  const roles = Array.from(
    new Set(
      rolesText
        .split(",")
        .map((item) => item.trim())
        .filter(Boolean),
    ),
  ).sort();
  if (roles.length === 0) return { roles: [], error: "empty" };
  if (roles.length > 20 || roles.some((role) => !ROLE_PATTERN.test(role))) {
    return { roles: [], error: "invalid" };
  }
  return { roles, error: null };
}

function capabilityKey(cap: ActionCapability): string {
  return `${cap.kind}:${cap.name}@${cap.version}`;
}

export default function ObjectActionsPanel({ code }: ObjectActionsPanelProps) {
  const { t } = useTranslation();
  const [view, setView] = useState<CapabilitiesView | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [kind, setKind] = useState<ActionKind>("ACTION");
  const [selectedKey, setSelectedKey] = useState("");
  const [rolesText, setRolesText] = useState("ONT05_OPERATOR");
  const [enabled, setEnabled] = useState(true);
  const [expectedRevision, setExpectedRevision] = useState("0");

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setView(await getOntologyActionsView(code));
    } catch (err: unknown) {
      if (isActionTimeout(err)) {
        setError(t("objectWorkbench.ontologyActionsPanel.timeout"));
      } else {
        setError(
          t("objectWorkbench.ontologyActionsPanel.loadFailed", {
            detail: String(actionErrorStatus(err) ?? err),
          }),
        );
      }
    } finally {
      setLoading(false);
    }
  }, [code, t]);

  useEffect(() => {
    void load();
  }, [load]);

  const selectableCaps = useMemo(
    () =>
      (view?.capabilities ?? []).filter(
        (cap) => cap.kind === kind && cap.status === "ENABLED" && cap.available,
      ),
    [view, kind],
  );

  useEffect(() => {
    if (!selectableCaps.some((cap) => capabilityKey(cap) === selectedKey)) {
      setSelectedKey(
        selectableCaps.length > 0 ? capabilityKey(selectableCaps[0]) : "",
      );
    }
  }, [selectableCaps, selectedKey]);

  const selectedCapability = useMemo(
    () =>
      selectableCaps.find((cap) => capabilityKey(cap) === selectedKey) ?? null,
    [selectableCaps, selectedKey],
  );

  const onKindChange = (nextKind: ActionKind) => {
    setKind(nextKind);
    setSelectedKey("");
    setFormError(null);
    setNotice(null);
  };

  const onSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setFormError(null);
    setNotice(null);
    if (!selectedCapability) {
      setFormError(t("objectWorkbench.ontologyActionsPanel.noCapabilities"));
      return;
    }
    const parsed = parseAndValidateRoles(rolesText);
    if (parsed.error === "forbidden") {
      setFormError(t("objectWorkbench.ontologyActionsPanel.forbidden"));
      return;
    }
    if (parsed.error === "empty" || parsed.error === "invalid") {
      setFormError(t("objectWorkbench.ontologyActionsPanel.invalidRoles"));
      return;
    }
    const revisionNumber = Number(expectedRevision);
    if (!Number.isInteger(revisionNumber) || revisionNumber < 0) {
      setFormError(t("objectWorkbench.ontologyActionsPanel.invalidRevision"));
      return;
    }
    setSaving(true);
    try {
      await saveOntologyBinding({
        objectCode: code,
        kind,
        capabilityName: selectedCapability.name,
        capabilityVersion: selectedCapability.version,
        allowedRoles: parsed.roles,
        enabled,
        expectedRevision: revisionNumber,
      });
      setNotice(t("objectWorkbench.ontologyActionsPanel.saved"));
      await load();
    } catch (err: unknown) {
      const status = actionErrorStatus(err);
      if (status === 409) {
        setFormError(t("objectWorkbench.ontologyActionsPanel.conflict"));
      } else if (status === 403) {
        setFormError(t("objectWorkbench.ontologyActionsPanel.unauthorized"));
      } else if (isActionTimeout(err)) {
        setFormError(t("objectWorkbench.ontologyActionsPanel.timeout"));
      } else {
        setFormError(
          t("objectWorkbench.ontologyActionsPanel.saveFailed", {
            detail: String(status ?? err),
          }),
        );
      }
    } finally {
      setSaving(false);
    }
  };

  if (loading) {
    return <span>{t("objectWorkbench.ontologyActionsPanel.loading")}</span>;
  }
  if (error) {
    return (
      <Space direction="vertical" style={{ width: "100%" }}>
        <Alert type="error" showIcon message={error} />
        <Button onClick={() => void load()}>
          {t("objectWorkbench.ontologyActionsPanel.retry")}
        </Button>
      </Space>
    );
  }
  if (!view || view.bindings.length === 0) {
    return (
      <Empty description={t("objectWorkbench.ontologyActionsPanel.empty")} />
    );
  }

  return (
    <Space direction="vertical" style={{ width: "100%" }} size={12}>
      <h3>{t("objectWorkbench.ontologyActionsPanel.title")}</h3>
      {KINDS.map((itemKind) => {
        const rows = view.bindings.filter((row) => row.kind === itemKind);
        const columns = [
          {
            title: t("objectWorkbench.ontologyActionsPanel.name"),
            dataIndex: "capabilityName",
            key: "capabilityName",
          },
          {
            title: t("objectWorkbench.ontologyActionsPanel.version"),
            dataIndex: "capabilityVersion",
            key: "capabilityVersion",
          },
          {
            title: t("objectWorkbench.ontologyActionsPanel.paramsSource"),
            key: "paramsSource",
            render: (_: unknown, row: ActionBinding) => {
              const cap = view.capabilities.find(
                (item) => item.id === row.capabilityId,
              );
              const fields = cap?.paramsSchema?.allowedFields ?? [];
              return `${cap?.handlerRef ?? "-"} (${fields.join(", ") || "-"})`;
            },
          },
          {
            title: t("objectWorkbench.ontologyActionsPanel.roles"),
            key: "roles",
            render: (_: unknown, row: ActionBinding) =>
              row.allowedRoles.join(", "),
          },
          {
            title: t("objectWorkbench.ontologyActionsPanel.status"),
            key: "status",
            render: (_: unknown, row: ActionBinding) => (
              <Tag color={row.effectiveAvailable ? "green" : "default"}>
                {row.effectiveAvailable
                  ? t("objectWorkbench.ontologyActionsPanel.enabled")
                  : t("objectWorkbench.ontologyActionsPanel.disabled")}
              </Tag>
            ),
          },
          {
            title: t("objectWorkbench.ontologyActionsPanel.disabledReason"),
            key: "disabledReason",
            render: (_: unknown, row: ActionBinding) =>
              row.disabledReason ?? "-",
          },
        ];
        return (
          <section
            key={itemKind}
            aria-label={t(`objectWorkbench.ontologyActionsPanel.kind.${itemKind}`)}
          >
            <h4>
              {t(`objectWorkbench.ontologyActionsPanel.kind.${itemKind}`)}
            </h4>
            <Table
              size="small"
              rowKey="id"
              pagination={false}
              columns={columns}
              dataSource={rows}
              locale={{
                emptyText: t(
                  "objectWorkbench.ontologyActionsPanel.categoryEmpty",
                ),
              }}
              scroll={{ x: "max-content" }}
            />
          </section>
        );
      })}

      <form onSubmit={onSubmit} aria-label={t("objectWorkbench.ontologyActionsPanel.bindTitle")}>
        <h4>{t("objectWorkbench.ontologyActionsPanel.bindTitle")}</h4>
        <Space direction="vertical" style={{ width: "100%" }}>
          <label>
            {t("objectWorkbench.ontologyActionsPanel.kindLabel")}
            <select
              aria-label={t("objectWorkbench.ontologyActionsPanel.kindLabel")}
              value={kind}
              onChange={(event) =>
                onKindChange(event.target.value as ActionKind)
              }
            >
              {KINDS.map((item) => (
                <option key={item} value={item}>
                  {t(`objectWorkbench.ontologyActionsPanel.kind.${item}`)}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t("objectWorkbench.ontologyActionsPanel.capability")}
            <select
              aria-label={t("objectWorkbench.ontologyActionsPanel.capability")}
              value={selectedKey}
              onChange={(event) => setSelectedKey(event.target.value)}
              disabled={selectableCaps.length === 0}
            >
              {selectableCaps.map((cap) => (
                <option key={capabilityKey(cap)} value={capabilityKey(cap)}>
                  {`${cap.name}@v${cap.version}`}
                </option>
              ))}
            </select>
          </label>
          <label>
            {t("objectWorkbench.ontologyActionsPanel.rolesLabel")}
            <input
              aria-label={t("objectWorkbench.ontologyActionsPanel.rolesLabel")}
              value={rolesText}
              onChange={(event) => setRolesText(event.target.value)}
              maxLength={512}
            />
          </label>
          <label>
            {t("objectWorkbench.ontologyActionsPanel.revisionLabel")}
            <input
              aria-label={t("objectWorkbench.ontologyActionsPanel.revisionLabel")}
              type="number"
              min={0}
              step={1}
              value={expectedRevision}
              onChange={(event) => setExpectedRevision(event.target.value)}
            />
          </label>
          <label>
            <input
              type="checkbox"
              checked={enabled}
              onChange={(event) => setEnabled(event.target.checked)}
            />
            {t("objectWorkbench.ontologyActionsPanel.enabledLabel")}
          </label>
          {formError && <Alert type="error" showIcon message={formError} />}
          {notice && <Alert type="success" showIcon message={notice} />}
          <Button type="primary" htmlType="submit" loading={saving}>
            {t("objectWorkbench.ontologyActionsPanel.save")}
          </Button>
        </Space>
      </form>
    </Space>
  );
}
