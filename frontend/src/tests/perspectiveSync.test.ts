/** NAV-09 · 视角参数与 URL 同步（纯函数）测试。 */
import { describe, expect, it } from "vitest";

import {
  PERSPECTIVE_QUERY_KEY,
  appendPerspectiveParam,
  readPerspectiveParam,
  resolveCenterPerspectiveParam,
  stripPerspectiveParam,
  writePerspectiveParam,
} from "../navigation/perspectiveSync";

const OTHER_QUERY =
  "tab=reports&draftKey=ont08-7&view=list&domain=PROCUREMENT&q=%E4%BE%9B&status=bound&page=2";

describe("NAV-09 perspectiveSync", () => {
  it("读取仅接受 business/technical；缺失或非法值返回 null", () => {
    expect(readPerspectiveParam("?perspective=business")).toBe("business");
    expect(readPerspectiveParam("perspective=technical")).toBe("technical");
    expect(readPerspectiveParam("?view=card")).toBeNull();
    expect(readPerspectiveParam("?perspective=other")).toBeNull();
    expect(readPerspectiveParam("")).toBeNull();
  });

  it("写入/清空 perspective 时保留其余 query（tab/draftKey/view/domain/q/status/page）", () => {
    const written = writePerspectiveParam(`?${OTHER_QUERY}`, "technical");
    expect(written.startsWith("?")).toBe(true);
    const params = new URLSearchParams(written.slice(1));
    expect(params.get(PERSPECTIVE_QUERY_KEY)).toBe("technical");
    expect(params.get("tab")).toBe("reports");
    expect(params.get("draftKey")).toBe("ont08-7");
    expect(params.get("view")).toBe("list");
    expect(params.get("domain")).toBe("PROCUREMENT");
    expect(params.get("q")).toBe("供");
    expect(params.get("status")).toBe("bound");
    expect(params.get("page")).toBe("2");

    const cleared = writePerspectiveParam(
      `?perspective=business&${OTHER_QUERY}`,
      null,
    );
    const clearedParams = new URLSearchParams(cleared.slice(1));
    expect(clearedParams.has(PERSPECTIVE_QUERY_KEY)).toBe(false);
    expect(clearedParams.get("view")).toBe("list");
    expect(clearedParams.get("draftKey")).toBe("ont08-7");
  });

  it("writePerspectiveParam 不占用 view=card|list，clean 后空参数返回空串", () => {
    expect(writePerspectiveParam("?view=card", "business")).toBe(
      "?view=card&perspective=business",
    );
    expect(writePerspectiveParam("?perspective=technical", null)).toBe("");
  });

  it("appendPerspectiveParam / stripPerspectiveParam 处理路径与已有 query", () => {
    expect(
      appendPerspectiveParam("/ontology?tab=class&draftKey=k", "technical"),
    ).toBe("/ontology?tab=class&draftKey=k&perspective=technical");
    expect(appendPerspectiveParam("/data-domains", "business")).toBe(
      "/data-domains?perspective=business",
    );
    expect(appendPerspectiveParam("/data-domains?perspective=technical", null)).toBe(
      "/data-domains",
    );
    expect(
      stripPerspectiveParam("/kpi-catalog?perspective=technical&view=card"),
    ).toBe("/kpi-catalog?view=card");
    expect(stripPerspectiveParam("/kpi-catalog?perspective=technical")).toBe(
      "/kpi-catalog",
    );
  });

  it("resolveCenterPerspectiveParam：合法值优先，非法回落默认/首个，空列表为 null", () => {
    expect(
      resolveCenterPerspectiveParam("?perspective=technical", ["business", "technical"], "business"),
    ).toBe("technical");
    expect(
      resolveCenterPerspectiveParam("?perspective=technical", ["business"], "business"),
    ).toBe("business");
    expect(
      resolveCenterPerspectiveParam("?perspective=other", ["business", "technical"], "technical"),
    ).toBe("technical");
    expect(
      resolveCenterPerspectiveParam("", ["technical", "business"], null),
    ).toBe("technical");
    expect(resolveCenterPerspectiveParam("?perspective=business", [], null)).toBeNull();
  });
});
