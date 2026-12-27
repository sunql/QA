/** ONT-07 · 画布视图（SVG 节点 / 边渲染，纯展示 + 回调）。
 *
 * 布局坐标来自父组件（网格默认 + 本机布局偏好）⇒ 拖动节点只改偏好，
 * 不触碰本体定义；边的受影响高亮按后端返回的 ``affectedEdgeKeys``（同一把边键）。
 */

import type { MouseEvent as ReactMouseEvent } from "react";
import { useTranslation } from "../../i18n";
import type { CanvasEdge, CanvasNode } from "../../types/ontologyCanvas";
import {
  GRID_GAP_X,
  GRID_GAP_Y,
  NODE_HEIGHT,
  NODE_WIDTH,
  type CanvasPoint,
} from "../../utils/canvasLayout";

interface CanvasGraphViewProps {
  nodes: CanvasNode[];
  edges: CanvasEdge[];
  positions: Map<string, CanvasPoint>;
  selectedKey: string | null;
  affectedEdgeKeys: ReadonlySet<string>;
  onSelect: (objectKey: string) => void;
  onNodeMouseDown: (
    event: ReactMouseEvent<SVGGElement>,
    objectKey: string,
  ) => void;
}

/** SVG 画布尺寸：按已定位节点的最大坐标撑开，不小于最小可见区。 */
function canvasExtent(positions: Map<string, CanvasPoint>): {
  width: number;
  height: number;
} {
  let maxX = 0;
  let maxY = 0;
  positions.forEach((point) => {
    maxX = Math.max(maxX, point.x);
    maxY = Math.max(maxY, point.y);
  });
  return {
    width: Math.max(maxX + NODE_WIDTH + GRID_GAP_X, 600),
    height: Math.max(maxY + NODE_HEIGHT + GRID_GAP_Y, 300),
  };
}

export default function CanvasGraphView({
  nodes,
  edges,
  positions,
  selectedKey,
  affectedEdgeKeys,
  onSelect,
  onNodeMouseDown,
}: CanvasGraphViewProps): JSX.Element {
  const { t } = useTranslation();
  const { width, height } = canvasExtent(positions);
  return (
    <div
      style={{
        overflow: "auto",
        maxHeight: 520,
        border: "1px solid #f0f0f0",
      }}
    >
      <svg width={width} height={height}>
        {edges.map((edge) => {
          const source = positions.get(edge.sourceKey);
          const target = positions.get(edge.targetKey);
          if (!source || !target) return null;
          const affected = affectedEdgeKeys.has(edge.objectKey);
          return (
            <line
              key={edge.objectKey}
              data-edge-key={edge.objectKey}
              x1={source.x + NODE_WIDTH / 2}
              y1={source.y + NODE_HEIGHT / 2}
              x2={target.x + NODE_WIDTH / 2}
              y2={target.y + NODE_HEIGHT / 2}
              stroke={affected ? "#fa8c16" : "#d9d9d9"}
              strokeWidth={affected ? 3 : 1}
            />
          );
        })}
        {nodes.map((node) => {
          const position = positions.get(node.objectKey);
          if (!position) return null;
          const selected = node.objectKey === selectedKey;
          return (
            <g
              key={node.objectKey}
              data-object-key={node.objectKey}
              transform={`translate(${position.x},${position.y})`}
              onMouseDown={(event) => onNodeMouseDown(event, node.objectKey)}
              onClick={() => onSelect(node.objectKey)}
              onKeyDown={(event) => {
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault();
                  onSelect(node.objectKey);
                }
              }}
              role="button"
              tabIndex={0}
              aria-label={node.code}
              style={{ cursor: "pointer" }}
            >
              <rect
                width={NODE_WIDTH}
                height={NODE_HEIGHT}
                rx={6}
                fill={selected ? "#e6f4ff" : "#fafafa"}
                stroke={selected ? "#1677ff" : "#d9d9d9"}
              />
              <text x={NODE_WIDTH / 2} y={20} textAnchor="middle" fontSize={12}>
                {node.code}
              </text>
              <text
                x={NODE_WIDTH / 2}
                y={36}
                textAnchor="middle"
                fontSize={10}
                fill="#888"
              >
                {node.kind === "CLASS"
                  ? node.objectType ?? t("forms.ontology.canvas.pendingGroup")
                  : t("forms.ontology.canvas.nodeKind.OBJECT")}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}
