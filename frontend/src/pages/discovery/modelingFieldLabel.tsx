/** ONT-08 · 表单字段的「归属」标注（字段名 + 一句「归哪一块管」）。
 *
 * 规范 §3.1：每个输入项都要让用户知道它管的是哪一块
 * （例如「备注（处置记录 · 会写进处置流水，可回查）」）。
 * 括号与前导空格**都在 i18n 词典里**（zh-CN 用全角括号，en-US 用半角）
 * ⇒ 组件里不写死标点。
 */

import { Typography } from "antd";

const { Text } = Typography;

/** 字段名 + 归属说明。 */
export function ModelingFieldLabel(props: {
  label: string;
  belongs: string;
}): JSX.Element {
  const { label, belongs } = props;
  return (
    <Text>
      {label}
      <Text type="secondary">{belongs}</Text>
    </Text>
  );
}
