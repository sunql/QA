/** ONT-07 · **多视图统一对象标识**（列表 / 卡片 / 层级树 / 画布共用）。
 *
 * 一句话
 * ------
 * 「同一个对象，在四个视图里是**同一个键**」—— 跨视图选中、撤销连线、定位
 * 都按这个键走 ⇒ 不再靠「显示名」匹配。
 *
 * 键的形状
 * --------
 * ``"<kind>:<code>"``（与后端 ``backend/app/services/ontology_object_key.py``
 * **逐条对齐** ⇒ 同一把键在前后端通用）：
 *
 * - ``class:<class_name>`` —— 本体类（用**稳定编码**，不用数据库 id）；
 * - ``object:<business_object_code>`` —— 业务对象；
 * - ``property:<class_name>.<property_name>`` —— 属性；
 * - ``join:<join_key>`` —— 物理映射边；
 * - ``relation:<source>#<relationType>#<target>`` —— 语义关系边（三元组）；
 * - ``inheritance:<child_class_name>`` —— 继承边（键=**子**类编码 ⇒ 天然唯一）；
 * - ``binding:<business_object_code>`` —— 业务对象 → 本体类的绑定边。
 *
 * ⚠️ **同名不同编码必须可区分**：显示名可重复 ⇒ 键里**绝不使用显示名**。
 */

/** 键的种类前缀（与后端同口径）。 */
export const OBJECT_KEY_KINDS = [
  "class",
  "object",
  "property",
  "join",
  "relation",
  "inheritance",
  "binding",
] as const;

/** 键种类。 */
export type ObjectKeyKind = (typeof OBJECT_KEY_KINDS)[number];

/** 键分隔符（``kind`` 与 ``code`` 之间）。 */
export const OBJECT_KEY_SEPARATOR = ":";

const KNOWN_KINDS = new Set<string>(OBJECT_KEY_KINDS);

/** 本体类的统一对象键。 */
export function classObjectKey(className: string): string {
  return `class${OBJECT_KEY_SEPARATOR}${className}`;
}

/** 业务对象的统一对象键。 */
export function businessObjectKey(code: string): string {
  return `object${OBJECT_KEY_SEPARATOR}${code}`;
}

/** 属性的统一对象键。 */
export function propertyObjectKey(className: string, propertyName: string): string {
  return `property${OBJECT_KEY_SEPARATOR}${className}.${propertyName}`;
}

/** 物理映射边的统一对象键。 */
export function joinObjectKey(joinKey: string): string {
  return `join${OBJECT_KEY_SEPARATOR}${joinKey}`;
}

/** 语义关系边的统一对象键（三元组 ⇒ 有向边天然可区分）。 */
export function relationObjectKey(
  sourceCode: string,
  relationType: string,
  targetCode: string,
): string {
  return `relation${OBJECT_KEY_SEPARATOR}${sourceCode}#${relationType}#${targetCode}`;
}

/** 继承边的统一对象键（键=子类编码 ⇒ 一个类至多一条继承边）。 */
export function inheritanceObjectKey(childClassName: string): string {
  return `inheritance${OBJECT_KEY_SEPARATOR}${childClassName}`;
}

/** 业务对象绑定边的统一对象键。 */
export function bindingObjectKey(businessObjectCode: string): string {
  return `binding${OBJECT_KEY_SEPARATOR}${businessObjectCode}`;
}

/** 取键的种类；不是合法键 ⇒ ``null``。 */
export function objectKeyKind(objectKey: string): ObjectKeyKind | null {
  const index = objectKey.indexOf(OBJECT_KEY_SEPARATOR);
  if (index <= 0) return null;
  const prefix = objectKey.slice(0, index);
  if (!KNOWN_KINDS.has(prefix)) return null;
  return prefix as ObjectKeyKind;
}

/** 取键的编码部分；不是合法键 ⇒ ``null``。 */
export function objectKeyCode(objectKey: string): string | null {
  const index = objectKey.indexOf(OBJECT_KEY_SEPARATOR);
  if (index <= 0) return null;
  const prefix = objectKey.slice(0, index);
  if (!KNOWN_KINDS.has(prefix)) return null;
  return objectKey.slice(index + 1);
}

/** 从统一对象键取回本体类编码（非类键 ⇒ ``null``）。 */
export function classCodeFromObjectKey(objectKey: string): string | null {
  if (objectKeyKind(objectKey) !== "class") return null;
  return objectKeyCode(objectKey);
}
