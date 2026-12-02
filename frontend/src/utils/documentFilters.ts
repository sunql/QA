/** 文档目录筛选字段（类型/状态下拉必须有 options，否则 antd Select 展开是空列表）。 */
import type { FilterField } from "../components/ontology/FilterBar";
import type { DictionaryOption } from "../hooks/useDictionaryItems";
import {
  DOCUMENT_STATUS_OPTIONS,
  DOCUMENT_TYPE_FALLBACK_OPTIONS,
} from "../types/document";

/**
 * @param typeOptions 文档类型下拉项（调用方从 `useDictionaryItems("DOCUMENT_TYPE", …)`
 *   传入字典 items；缺省用静态兜底常量 —— 纯 util 不能用 hook，兜底保证下拉不为空）。
 */
export function documentFilterFields(
  typeOptions: readonly DictionaryOption[] = DOCUMENT_TYPE_FALLBACK_OPTIONS,
): FilterField[] {
  return [
    { key: "documentId", label: "文档编号" },
    {
      key: "documentType",
      label: "类型",
      type: "select",
      options: typeOptions.map((item) => ({
        value: String(item.value),
        label: item.label,
      })),
    },
    {
      key: "status",
      label: "状态",
      type: "select",
      options: [
        ...DOCUMENT_STATUS_OPTIONS.map((item) => ({
          value: String(item.value),
          label: item.label,
        })),
        // 库 CHECK 允许 ARCHIVED，但类型词表没有它 —— 筛选仍应能选中已归档文档
        { value: "ARCHIVED", label: "已归档" },
      ],
    },
  ];
}
