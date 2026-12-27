/** ONT-07 · 画布布局偏好纯函数（本机存储、按用户隔离、不信任本地数据）。 */
import { describe, expect, it } from "vitest";
import {
  clearCanvasLayout,
  computeGridPositions,
  GRID_COLUMNS,
  GRID_GAP_X,
  GRID_GAP_Y,
  isCanvasPoint,
  layoutStorageKey,
  LAYOUT_STORAGE_PREFIX,
  loadCanvasLayout,
  mergeLayoutPositions,
  moveNodeInLayout,
  NODE_HEIGHT,
  NODE_WIDTH,
  saveCanvasLayout,
} from "../utils/canvasLayout";

describe("canvasLayout", () => {
  it("布局存储键按用户隔离（匿名单独一档）", () => {
    expect(layoutStorageKey(7)).toBe(`${LAYOUT_STORAGE_PREFIX}:7`);
    expect(layoutStorageKey("u-1")).toBe(`${LAYOUT_STORAGE_PREFIX}:u-1`);
    expect(layoutStorageKey(null)).toBe(`${LAYOUT_STORAGE_PREFIX}:anonymous`);
    expect(layoutStorageKey(undefined)).toBe(`${LAYOUT_STORAGE_PREFIX}:anonymous`);
  });

  it("网格布局确定且可复算", () => {
    const nodes = [{ objectKey: "class:A" }, { objectKey: "class:B" }];
    const first = computeGridPositions(nodes);
    const second = computeGridPositions(nodes);
    expect(first).toEqual(second);
    expect(first["class:A"]).toEqual({ x: 0, y: 0 });
    expect(first["class:B"]).toEqual({ x: NODE_WIDTH + GRID_GAP_X, y: 0 });
    const wrapped = computeGridPositions(
      Array.from({ length: GRID_COLUMNS + 1 }, (_, i) => ({
        objectKey: `class:N${i}`,
      })),
    );
    expect(wrapped[`class:N${GRID_COLUMNS}`]).toEqual({
      x: 0,
      y: NODE_HEIGHT + GRID_GAP_Y,
    });
  });

  it("写入 / 读取 / 清除布局偏好；损坏或非有限数内容被丢弃", () => {
    localStorage.clear();
    const key = "test.layout";
    saveCanvasLayout(key, { "class:A": { x: 10, y: 20 } });
    expect(loadCanvasLayout(key)).toEqual({ "class:A": { x: 10, y: 20 } });

    localStorage.setItem(
      key,
      JSON.stringify({
        "class:A": { x: 1, y: 2 },
        "class:B": { x: "bad", y: 2 },
        "class:C": null,
        "class:D": [1, 2],
      }),
    );
    expect(loadCanvasLayout(key)).toEqual({ "class:A": { x: 1, y: 2 } });

    localStorage.setItem(key, "{not json");
    expect(loadCanvasLayout(key)).toEqual({});
    localStorage.setItem(key, "[1,2,3]");
    expect(loadCanvasLayout(key)).toEqual({});

    clearCanvasLayout(key);
    expect(localStorage.getItem(key)).toBeNull();
    expect(loadCanvasLayout(key)).toEqual({});
  });

  it("isCanvasPoint 只接受有限坐标；移动节点不可变且坐标取整非负", () => {
    expect(isCanvasPoint({ x: 0, y: 0 })).toBe(true);
    expect(isCanvasPoint({ x: Number.NaN, y: 0 })).toBe(false);
    expect(isCanvasPoint({ x: Infinity, y: 0 })).toBe(false);
    expect(isCanvasPoint(null)).toBe(false);

    const before = { "class:A": { x: 1, y: 2 } };
    const after = moveNodeInLayout(before, "class:A", -5.4, 12.6);
    expect(after["class:A"]).toEqual({ x: 0, y: 13 });
    expect(before["class:A"]).toEqual({ x: 1, y: 2 });
    const added = moveNodeInLayout(before, "class:B", 30, 40);
    expect(added["class:B"]).toEqual({ x: 30, y: 40 });
    expect(before).not.toHaveProperty("class:B");
  });

  it("合并布局：偏好优先，其余回退网格；丢弃已不存在的节点", () => {
    const nodes = [{ objectKey: "class:A" }, { objectKey: "class:B" }];
    const merged = mergeLayoutPositions(nodes, {
      "class:B": { x: 300, y: 400 },
      "class:GHOST": { x: 1, y: 1 },
    });
    expect(merged.get("class:A")).toEqual({ x: 0, y: 0 });
    expect(merged.get("class:B")).toEqual({ x: 300, y: 400 });
    expect(merged.has("class:GHOST")).toBe(false);
  });
});
