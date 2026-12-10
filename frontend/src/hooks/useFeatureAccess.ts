/** 确定性功能入口的表级可用性（spec §10/§13）。
 *
 * 可用性由后端 `GET /data-permissions/feature-access` 计算（物理表随本体绑定
 * 漂移，前端硬编码必失真 —— 详见后端 `data_permission_feature_access`）。
 *
 * ## 失败取舍：**fail-open（放行）**
 *
 * 请求失败 / 尚未返回时，`isAllowed` 一律返回 `true`：
 *
 * - 入口若因权限接口故障被全藏，用户会失去**本来有权**的功能（可用性故障
 *   被放大成功能缺失）；
 * - 真正越权的执行仍由**执行层 403 兜底**（SQL Guard 表级守卫），前端隐藏
 *   只是体验优化，不是安全边界；
 * - `available: false` 暴露「可用性数据没拿到」，调用方如需严格模式可自行降级
 *   （例如展示维护提示），默认仍放行。
 */

import { useCallback, useEffect, useState } from "react";
import { getFeatureAccess } from "../api/dataPermission";

/** 功能码 → 是否可用。未知码默认放行（后端注册表新增时前端不被先行阻塞）。 */
type FeatureAccessMap = Readonly<Record<string, boolean>>;

export interface FeatureAccessState {
  /** 该功能是否可用（fail-open：加载中 / 请求失败 / 未知码 ⇒ true）。 */
  isAllowed: (code: string) => boolean;
  /** 可用性请求是否仍在进行。 */
  loading: boolean;
  /** 可用性数据是否成功拿到；`false` 表示走了 fail-open。 */
  available: boolean;
}

const EMPTY_MAP: FeatureAccessMap = {};

export function useFeatureAccess(datasourceId: number): FeatureAccessState {
  const [accessMap, setAccessMap] = useState<FeatureAccessMap>(EMPTY_MAP);
  const [loading, setLoading] = useState(true);
  const [available, setAvailable] = useState(true);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setAvailable(true);
    void getFeatureAccess(datasourceId)
      .then((data) => {
        if (!alive) return;
        // 不可变更新：新建映射，不原地改。
        const next: Record<string, boolean> = {};
        for (const item of data.features) next[item.code] = item.allowed;
        setAccessMap(next);
      })
      .catch(() => {
        if (!alive) return;
        // fail-open：清空映射 ⇒ isAllowed 对一切 code 返回 true（执行层兜底）。
        setAccessMap(EMPTY_MAP);
        setAvailable(false);
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [datasourceId]);

  const isAllowed = useCallback(
    (code: string) => accessMap[code] ?? true,
    [accessMap],
  );

  return { isAllowed, loading, available };
}
