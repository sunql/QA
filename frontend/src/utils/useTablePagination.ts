/**
 * 标准化 antd Table 分页配置 hook（2026-09-19 复盘）。
 *
 * 历史 bug：OntologyPropertyAdminPage 等页用
 * `pagination={{ pageSize: 20, showSizeChanger: true }}` 硬编码，
 * 但 antd 5 不暴露 `pageSizeOptions` 时 showSizeChanger 下拉只能切到默认 pageSize，
 * 用户反馈「分页不可用、只能 2 条每页、修改不了」。实际是 dataSource 命中条数少
 * 时 antd 自动调整 pageSize 到「数据条数」并锁住，但下拉仍然只显示 20 一个选项。
 *
 * 修法：state 化 current + pageSize + 显式 pageSizeOptions + showQuickJumper，
 * 让用户能稳定切 10/20/50/100。showTotal 用 i18n `common.totalItems` 模板。
 *
 * 用法：
 *   const { pagination } = useTablePagination();
 *   <Table pagination={pagination} dataSource={items} columns={cols} />
 *
 * 【仓库通用分页模板】列表页的 antd Table 一律用本 hook，禁止硬编码
 * `pagination={{ pageSize: N }}`（缺 sizeChanger/quickJumper/total，且各页口径不一）。
 * 客户端分页：`<Table pagination={pagination} dataSource={rows} />`
 * 服务端分页：`useTablePagination({ serverTotal })` + `state` 算 limit/offset 发请求，
 *   过滤条件变化时用 `setPage(1)`（保留用户选的 pageSize）。
 * 弹窗内小表格用 `pagination={false}`（不翻页，属另一语义，不套本模板）。
 * 强制口径见 `Harness/rules/前端列表分页规范.md`，守卫测试见
 * `frontend/src/tests/listPaginationTemplate.test.ts`。
 */

import { useCallback, useState } from "react";
import type { TablePaginationConfig } from "antd";
import { useTranslation } from "../i18n";

/** 统一的页大小选项。导出常量以便测试和其他地方复用（如后端 limit 校验）。 */
export const TABLE_PAGE_SIZES: readonly number[] = [10, 20, 50, 100];

export interface TablePaginationState {
  current: number;
  pageSize: number;
}

/**
 * 返回 antd Table `pagination` 字段。
 * - 默认 current=1, pageSize=20
 * - showSizeChanger / showQuickJumper 都开
 * - 用户切换页/页大小后状态保留（弹窗关闭再开仍记得页大小）
 * - showTotal 用 i18n 文案
 */
export function useTablePagination(options?: {
  /** 服务端分页模式：传入后端 total，antd 据此算页数（不传 = 客户端分页，行为不变）。 */
  serverTotal?: number;
}): {
  pagination: TablePaginationConfig;
  reset: () => void;
  setPage: (page: number) => void;
  /** 当前分页状态：服务端模式下页面用它算 limit/offset 发请求。 */
  state: TablePaginationState;
} {
  const { t } = useTranslation();
  const [state, setState] = useState<TablePaginationState>({
    current: 1,
    pageSize: 20,
  });

  const pagination: TablePaginationConfig = {
    current: state.current,
    pageSize: state.pageSize,
    showSizeChanger: true,
    pageSizeOptions: TABLE_PAGE_SIZES.map(String),
    showQuickJumper: true,
    showTotal: (total: number) => t("common.totalItems", { total }),
    // 服务端模式下 total 来自后端信封；客户端模式不传 → antd 用 dataSource 长度（原行为）
    ...(options?.serverTotal !== undefined ? { total: options.serverTotal } : {}),
    onChange: (current, pageSize) => setState({ current, pageSize }),
  };

  // reset / setPage 用 useCallback 固定身份 ⇒ 消费方可以安全地把它们放进
  // useCallback / useEffect 依赖里（否则每次渲染都是新函数 ⇒ 依赖数组永远变）。
  const reset = useCallback(() => setState({ current: 1, pageSize: 20 }), []);
  // 切换过滤条件时回到第 1 页，但保留用户选的 pageSize。
  // 单独 reset() 会把 pageSize 也回到 20，影响用户已经调好的页大小。
  const setPage = useCallback(
    (page: number) => setState((s) => ({ ...s, current: page })),
    [],
  );

  return {
    pagination,
    reset,
    setPage,
    state,
  };
}