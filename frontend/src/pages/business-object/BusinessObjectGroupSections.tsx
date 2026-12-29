/** C01 · 业务对象分组区块（卡片 / 列表共用；纯展示）。
 *
 * 每组：标题（组值 / 未维护）+ 计数 + 组内容（由调用方按视图渲染）。
 */
import type { ReactNode } from "react";

import {
  groupBusinessObjects,
  type BusinessObjectGroup,
} from "./businessObjectGrouping";
import styles from "./BusinessObjectGroupSections.module.css";

export { groupBusinessObjects };
export type { BusinessObjectGroup };

export interface BusinessObjectGroupSectionsProps {
  groups: readonly BusinessObjectGroup[];
  labelFor: (group: BusinessObjectGroup) => string;
  children: (group: BusinessObjectGroup) => ReactNode;
}

export default function BusinessObjectGroupSections(
  props: BusinessObjectGroupSectionsProps,
): JSX.Element {
  const { groups, labelFor, children } = props;
  return (
    <div className={styles.wrapper} data-testid="bizobj-groups">
      {groups.map((group) => (
        <section
          key={group.key}
          className={styles.group}
          data-testid={`bizobj-group-${group.key}`}
          data-missing={group.missing ? "true" : "false"}
        >
          <div className={styles.header}>
            <span
              className={styles.title}
              data-testid={`bizobj-group-title-${group.key}`}
            >
              {labelFor(group)}
            </span>
            <span
              className={styles.count}
              data-testid={`bizobj-group-count-${group.key}`}
            >
              {group.rows.length}
            </span>
          </div>
          <div className={styles.body}>{children(group)}</div>
        </section>
      ))}
    </div>
  );
}
