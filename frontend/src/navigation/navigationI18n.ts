/** 导航 labelKey 解析（统一 i18n 出口）。
 *
 * 契约为 `nav.center.<code>` 与 `nav.center.<code>.short`：在 i18next 的
 * 点分嵌套资源里同名前缀不能既是字符串又是对象，因此短名统一指向
 * `nav.centerShort.<code>` 资源；其余键原样交给 t()。
 */
export function resolveNavLabelKey(labelKey: string): string {
  const centerPrefix = "nav.center.";
  const shortSuffix = ".short";
  if (labelKey.startsWith(centerPrefix) && labelKey.endsWith(shortSuffix)) {
    const code = labelKey.slice(
      centerPrefix.length,
      labelKey.length - shortSuffix.length,
    );
    if (code.length > 0) return `nav.centerShort.${code}`;
  }
  return labelKey;
}

type TranslateFn = (key: string, vars?: never) => string;

export function translateNavLabel(
  t: TranslateFn,
  labelKey: string,
): string {
  return t(resolveNavLabelKey(labelKey));
}
