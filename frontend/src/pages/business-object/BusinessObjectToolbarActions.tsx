/** UI-V07 · V31 业务对象页「新建」操作区（与页面标题同排）。
 *
 * 设计口径（任务书 UI-V07 §3.2）：
 * - 主操作合并为一个「新建」下拉：新建业务对象 + 建模向导都在里面 ⇒ 标题行只留一个主入口；
 * - **建模保留独立授权**：建模入口的显隐与「维护权」分开判定
 *   （`canModel` 缺省为 true ⇒ 沿用现有口径：建模入口不按维护权隐藏）；
 * - 无写权限时「新建」整个不出现（不给必然失败的入口）。
 */

import { DownOutlined } from "@ant-design/icons";
import { Button, Dropdown, Tooltip } from "antd";
import type { MenuProps } from "antd";

import { useTranslation } from "../../i18n";
import { useToolbarText } from "./businessObjectToolbarText";
import styles from "./BusinessObjectToolbarActions.module.css";

export interface BusinessObjectToolbarActionsProps {
  /** 是否具备维护权（无则不展示「新建业务对象」入口）。 */
  canMaintain: boolean;
  /** 是否展示建模向导入口（独立于维护权；缺省沿用现有口径 = 展示）。 */
  canModel?: boolean;
  onCreate: () => void;
  onOpenModeling: () => void;
}

export default function BusinessObjectToolbarActions(
  props: BusinessObjectToolbarActionsProps,
): JSX.Element | null {
  const { canMaintain, canModel = true, onCreate, onOpenModeling } = props;
  const { t } = useTranslation();
  const text = useToolbarText();

  // 无维护权 ⇒ 「新建」不出现；建模入口按自己的口径单独判定。
  if (!canMaintain) {
    if (!canModel) return null;
    return (
      <Tooltip title={t("businessObject.actionHint.modeling")}>
        <Button onClick={onOpenModeling} data-testid="bizobj-modeling-button">
          {t("objectWorkbench.list.newModeling")}
        </Button>
      </Tooltip>
    );
  }

  // 不可变拼装：建模条目按自己的口径决定在不在（不原地 push）。
  const items: MenuProps["items"] = [
    {
      key: "create",
      label: (
        <Tooltip title={t("businessObject.actionHint.create")}>
          <span className={styles.menuLabel}>{t("businessObject.newButton")}</span>
        </Tooltip>
      ),
    },
    ...(canModel
      ? [
          {
            key: "modeling",
            label: (
              <Tooltip title={t("businessObject.actionHint.modeling")}>
                <span className={styles.menuLabel}>
                  {t("objectWorkbench.list.newModeling")}
                </span>
              </Tooltip>
            ),
          },
        ]
      : []),
  ];

  const onMenuClick: MenuProps["onClick"] = ({ key }) => {
    if (key === "modeling") {
      onOpenModeling();
      return;
    }
    onCreate();
  };

  return (
    <Dropdown menu={{ items, onClick: onMenuClick }} trigger={["click"]}>
      <Button
        type="primary"
        data-testid="bizobj-new-menu"
        aria-haspopup="menu"
        icon={<DownOutlined />}
        iconPosition="end"
      >
        {text("newMenu")}
      </Button>
    </Dropdown>
  );
}
