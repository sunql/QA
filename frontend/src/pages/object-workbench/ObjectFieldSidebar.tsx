/**
 * 对象工作台 —— 字段侧栏（ONT-02.T04）。
 *
 * 键盘可达：条目是原生 ``<button>``（Enter / Space 天然可用），并带
 * ``aria-label`` / ``aria-current``；搜索框有 ``aria-label``。
 */
import { useMemo } from "react";
import { Empty, Input, Tag, Tooltip } from "antd";
import { useTranslation } from "../../i18n";
import type { WorkbenchField } from "../../types/objectWorkbench";

export interface ObjectFieldSidebarProps {
  fields: WorkbenchField[];
  keyword: string;
  onKeywordChange: (value: string) => void;
  selectedFieldId: number | null;
  onSelect: (field: WorkbenchField) => void;
  onEdit: (field: WorkbenchField, trigger: HTMLElement | null) => void;
  disabled: boolean;
}

export default function ObjectFieldSidebar({
  fields,
  keyword,
  onKeywordChange,
  selectedFieldId,
  onSelect,
  onEdit,
  disabled,
}: ObjectFieldSidebarProps) {
  const { t } = useTranslation();

  const visible = useMemo(() => {
    const needle = keyword.trim().toLowerCase();
    if (!needle) return fields;
    return fields.filter((field) =>
      [
        field.technicalName,
        field.businessName ?? "",
        field.className,
        field.source ?? "",
        field.unit ?? "",
      ]
        .join(" ")
        .toLowerCase()
        .includes(needle),
    );
  }, [fields, keyword]);

  return (
    <aside
      aria-label={t("objectWorkbench.sidebar.label")}
      style={{
        width: 280,
        flex: "0 0 280px",
        borderRight: "1px solid var(--ant-color-border-secondary, #f0f0f0)",
        padding: 12,
        overflow: "auto",
      }}
    >
      <Input.Search
        allowClear
        aria-label={t("objectWorkbench.sidebar.searchLabel")}
        placeholder={t("objectWorkbench.sidebar.searchPlaceholder")}
        value={keyword}
        onChange={(event) => onKeywordChange(event.target.value)}
        style={{ marginBottom: 12 }}
      />
      {visible.length === 0 ? (
        <Empty
          image={Empty.PRESENTED_IMAGE_SIMPLE}
          description={t("objectWorkbench.sidebar.empty")}
        />
      ) : (
        <ul style={{ listStyle: "none", margin: 0, padding: 0 }}>
          {visible.map((field) => (
            <li key={field.id} style={{ marginBottom: 6 }}>
              <button
                type="button"
                aria-current={selectedFieldId === field.id}
                aria-label={t("objectWorkbench.sidebar.itemLabel", {
                  name: field.businessName ?? field.technicalName,
                  technical: field.technicalName,
                })}
                onClick={() => onSelect(field)}
                onDoubleClick={(event) =>
                  onEdit(field, event.currentTarget as HTMLElement)
                }
                style={{
                  width: "100%",
                  textAlign: "left",
                  cursor: "pointer",
                  padding: "6px 8px",
                  borderRadius: 6,
                  border: "1px solid",
                  borderColor:
                    selectedFieldId === field.id
                      ? "var(--ant-color-primary, #1677ff)"
                      : "var(--ant-color-border-secondary, #f0f0f0)",
                  background:
                    selectedFieldId === field.id
                      ? "var(--ant-color-primary-bg, #e6f4ff)"
                      : "transparent",
                  color: "inherit",
                }}
              >
                {/* 侧栏项压成**两行**：第一行业务名 + 共享徽标，第二行技术名。
                    此前每项还挂「类名 / 单位 / 共享」三个标签 ⇒ 侧栏极长且挤
                    （2026-12-15 本地反馈截图）。类名/单位在字段抽屉里看。 */}
                <div
                  style={{
                    display: "flex",
                    alignItems: "center",
                    gap: 6,
                    justifyContent: "space-between",
                  }}
                >
                  <span
                    style={{
                      fontWeight: 600,
                      overflow: "hidden",
                      textOverflow: "ellipsis",
                      whiteSpace: "nowrap",
                    }}
                  >
                    {field.businessName ?? field.technicalName}
                  </span>
                  {field.impactObjectCodes.length > 0 ? (
                    <Tooltip title={t("objectWorkbench.field.sharedHint")}>
                      <Tag style={{ marginInlineEnd: 0 }} color="orange">
                        {t("objectWorkbench.field.sharedTag")}
                      </Tag>
                    </Tooltip>
                  ) : null}
                </div>
                <div
                  style={{
                    fontSize: 12,
                    opacity: 0.75,
                    overflow: "hidden",
                    textOverflow: "ellipsis",
                    whiteSpace: "nowrap",
                  }}
                >
                  {field.technicalName}
                </div>
              </button>
            </li>
          ))}
        </ul>
      )}
      <button
        type="button"
        aria-label={t("objectWorkbench.sidebar.editFirst")}
        disabled={disabled || visible.length === 0}
        onClick={(event) => {
          const target = visible[0];
          if (target) onEdit(target, event.currentTarget);
        }}
        style={{
          marginTop: 12,
          width: "100%",
          cursor: disabled ? "not-allowed" : "pointer",
        }}
      >
        {t("objectWorkbench.sidebar.editFirst")}
      </button>
    </aside>
  );
}
