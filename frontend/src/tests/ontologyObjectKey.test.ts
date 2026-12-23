/** ONT-07 · 多视图统一对象键（前端侧）单元测试。
 *
 * ⚠️ **与后端逐条对齐**（``backend/app/services/ontology_object_key.py``）：
 * 前后端必须产出**同一把键** ⇒ 跨视图选中 / 撤销连线才对得上。
 */

import { describe, expect, it } from "vitest";
import {
  bindingObjectKey,
  businessObjectKey,
  classCodeFromObjectKey,
  classObjectKey,
  inheritanceObjectKey,
  joinObjectKey,
  objectKeyCode,
  objectKeyKind,
  propertyObjectKey,
  relationObjectKey,
} from "../utils/ontologyObjectKey";

describe("ontologyObjectKey", () => {
  it("本体类键用稳定编码而不是显示名", () => {
    expect(classObjectKey("Supplier")).toBe("class:Supplier");
    // 同名不同编码 ⇒ 键必须可区分
    expect(classObjectKey("同名A")).not.toBe(classObjectKey("同名B"));
  });

  it("业务对象 / 属性 / 物理映射 / 关系 / 继承 / 绑定键形状固定", () => {
    expect(businessObjectKey("PUR_ORDER")).toBe("object:PUR_ORDER");
    expect(propertyObjectKey("Supplier", "id")).toBe("property:Supplier.id");
    expect(joinObjectKey("jk-1")).toBe("join:jk-1");
    expect(relationObjectKey("A", "SUPPLIES", "B")).toBe("relation:A#SUPPLIES#B");
    expect(inheritanceObjectKey("B")).toBe("inheritance:B");
    expect(bindingObjectKey("PUR_ORDER")).toBe("binding:PUR_ORDER");
  });

  it("取种类与编码：非法键返回 null", () => {
    expect(objectKeyKind("class:A")).toBe("class");
    expect(objectKeyCode("class:A")).toBe("A");
    expect(objectKeyKind("nope")).toBeNull();
    expect(objectKeyCode("nope")).toBeNull();
    expect(objectKeyKind("unknownKind:A")).toBeNull();
  });

  it("只有类键能取回类编码", () => {
    expect(classCodeFromObjectKey("class:A")).toBe("A");
    expect(classCodeFromObjectKey("object:A")).toBeNull();
    expect(classCodeFromObjectKey("relation:A#X#B")).toBeNull();
  });
});
