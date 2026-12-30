/**
 * UI-V15 · V1.3「V31 实拍」的**计算样式实测**模块（非 spec，不被 vitest 收集）。
 *
 * 纪律：**只读**真实 DOM（`getComputedStyle` / `getBoundingClientRect`），
 * 禁止改 DOM / 替换样式 / 伪造状态。
 *
 * 与采集编排（`v13D01Before.ts`）分离的原因：实测代码体量大且自成一体，
 * 混在一起会让两个文件都超出行数上限（仓库约束：文件 < 800 行）。
 */
import type { Page } from "@playwright/test";

/** 真实计算样式实测（只读，不改 DOM）。 */
export async function measure(page: Page): Promise<Record<string, unknown>> {
  return page.evaluate(() => {
    const pick = <T extends Element>(selector: string): T | null =>
      document.querySelector<T>(selector);
    const rectOf = (el: Element | null): Record<string, number> | null =>
      el
        ? {
            width: Math.round(el.getBoundingClientRect().width * 100) / 100,
            height: Math.round(el.getBoundingClientRect().height * 100) / 100,
            top: Math.round(el.getBoundingClientRect().top * 100) / 100,
            left: Math.round(el.getBoundingClientRect().left * 100) / 100,
          }
        : null;
    // getPropertyValue 只认 CSS 连字符写法 ⇒ camelCase 属性名统一转 kebab-case。
    const toCssName = (prop: string): string =>
      prop.replace(/[A-Z]/g, (char) => `-${char.toLowerCase()}`);
    const styleOf = (
      el: Element | null,
      props: string[],
    ): Record<string, string> | null => {
      if (!el) return null;
      const computed = getComputedStyle(el);
      const out: Record<string, string> = {};
      for (const prop of props) {
        out[prop] = computed.getPropertyValue(toCssName(prop)).trim();
      }
      return out;
    };
    const textProps = [
      "fontSize",
      "fontWeight",
      "lineHeight",
      "color",
      "backgroundColor",
    ];

    const topbar = pick('[data-testid="center-topbar"]');
    const rail = pick('[data-testid="center-rail"]');
    const railActive = pick('[data-testid="center-rail"] button[data-active="true"]');
    const railNormal = pick(
      '[data-testid="center-rail"] button:not([data-active="true"])',
    );
    // ⚠️ 必须限定直接子级：antd 图标自身是 <span class="anticon">，
    //    不限定时会命中图标容器（22px）而不是文字标签。
    const railLabelOf = (el: Element | null): Element | null =>
      el ? el.querySelector(":scope > span:last-of-type") : null;
    const secondary = pick('[data-testid="center-secondary"]');
    const secondaryTitle = pick('[data-testid="center-secondary-title"]');
    const groupHeader = pick('[data-nav-group="group.data.business.architecture"]');
    const groupLabel = groupHeader
      ? groupHeader.querySelector("span")
      : null;
    const activeLeaf = pick('[data-nav-item="item.businessObjects"]');
    const pageHeader = pick('[data-testid="page-header"]');
    const pageTitle = pick('[data-testid="page-header"] h1');
    const grid = pick('[data-testid="ont01-card-grid"]');
    const firstCard = pick('[data-testid^="ont01-card-item-"]');
    const cardName = pick('[data-testid^="ont01-link-"]');
    const cardStatusTag = pick('[data-testid^="ont01-card-status-"] .ant-tag');
    // 只取 antd 输入框（Select 的隐藏 input 也带 placeholder，会误命中）。
    const toolbarSearch = pick('[data-testid="page-header"] input.ant-input');
    const perspectiveSwitch = pick('[data-testid="perspective-switch"]');
    const pagePerspectiveSwitch = pick('[data-testid="nav05-perspective-switcher"]');
    const workspace = pick('[data-testid="center-workspace"]');
    const workspaceScroll = pick('[data-testid="center-workspace-scroll"]');

    /**
     * 卡片排版实测（对应 UI-V15-A §5.4 第 27/28/37/46 行）。
     *
     * CSS Module 类名会被哈希 ⇒ 一律用 `data-testid` + 元素位置定位，不依赖类名。
     * 名称锚点内恒为 `nameText` + `code` 两个直接 `<span>`；只有两个时才取第二个
     * 作「编码」，避免把名称重复测成编码。
     */
    const buildCardTypography = (): Record<string, unknown> => {
      const name = pick('[data-testid^="ont01-link-"]');
      const nameSpans = name
        ? Array.from(name.querySelectorAll(":scope > span"))
        : [];
      const nameText = nameSpans[0] ?? null;
      const codeText =
        nameSpans.length > 1 ? (nameSpans[nameSpans.length - 1] ?? null) : null;
      const icon = pick('[data-testid^="ont01-card-icon-"]');
      return {
        icon: styleOf(icon, textProps),
        // C01：图标按对象类型区分（data-kind = supplier/material/order/receipt/unknown）。
        iconKind: icon?.getAttribute("data-kind") ?? null,
        name: styleOf(nameText, textProps),
        // C01：对象码在**业务视角**不渲染 ⇒ 此处可能为 null（= 未渲染，不是测量失败）。
        code: styleOf(codeText, textProps),
        domain: styleOf(pick('[data-testid^="ont01-card-domain-"]'), textProps),
        // C01：责任部门 / 责任人**各自独立**两行。
        responsibility: styleOf(
          pick('[data-testid^="ont01-card-responsibility-"]'),
          textProps,
        ),
        department: styleOf(pick('[data-testid^="ont01-card-department-"]'), textProps),
        user: styleOf(pick('[data-testid^="ont01-card-user-"]'), textProps),
        description: styleOf(
          pick('[data-testid^="ont01-card-description-"]'),
          textProps,
        ),
      };
    };

    /**
     * 分组区实测（C01 · 对象类型 / 责任部门 / 责任人 + 未维护组）。
     *
     * 分组由 URL `?group=type|department|user` 驱动（缺省 `none` = 不分组）。
     */
    const buildGroupSections = (): Record<string, unknown> => {
      const wrapper = pick('[data-testid="bizobj-groups"]');
      const titles = Array.from(
        document.querySelectorAll('[data-testid^="bizobj-group-title-"]'),
      ).map((node) => (node.textContent ?? "").trim());
      return {
        present: wrapper !== null,
        titleCount: titles.length,
        titles,
        dimension:
          new URLSearchParams(window.location.search).get("group") ?? "none",
      };
    };

    /** 工具条实测：行数 / 行高 / 是否换行（视觉标准「1440 下筛选不换行」）。 */
    const buildToolbar = (): Record<string, unknown> => {
      const rows = Array.from(
        document.querySelectorAll('[data-testid="bizobj-toolbar-row"]'),
      );
      return {
        rowCount: rows.length,
        rowHeights: rows.map(
          (row) => Math.round(row.getBoundingClientRect().height * 100) / 100,
        ),
        rowFlexWrap: rows.map((row) => getComputedStyle(row).flexWrap),
      };
    };

    /**
     * 搜索实测：工作区搜索框（内层 input + antd affix 包装层）与二级栏搜索。
     *
     * 圆角画在 affix 包装层（antd v5 `allowClear`）⇒ 圆角必须量包装层，
     * 内层 input 自身恒为 0px。
     */
    const buildSearch = (): Record<string, unknown> => {
      const searchInput = pick('[data-testid="bizobj-search"]');
      const wrapper = (
        searchInput?.closest(".ant-input-affix-wrapper") ?? null
      ) as HTMLElement | null;
      const secondary = pick('[data-testid="center-secondary-search"]');
      return {
        toolbar: {
          rect: rectOf(toolbarSearch),
          style: styleOf(toolbarSearch, [
            "borderRadius",
            "width",
            "fontSize",
          ]),
          wrapper: {
            rect: rectOf(wrapper),
            style: styleOf(wrapper, [
              "borderRadius",
              "width",
              "fontSize",
              "height",
            ]),
          },
        },
        secondary: {
          rect: rectOf(secondary),
          style: styleOf(secondary, ["borderRadius", "width"]),
        },
      };
    };

    /** 全局错误提示条数（DEV-16：改前 13 条堆叠满屏 ⇒ 改后应为 1 条单槽位）。 */
    const buildToasts = (): Record<string, unknown> => ({
      count: document.querySelectorAll(".ant-message-notice").length,
      texts: Array.from(
        document.querySelectorAll(".ant-message-notice-content"),
      ).map((node) => (node.textContent ?? "").trim()),
    });

    /** 触控目标（视觉标准「触控目标建议 44px」）与键盘可达（role/tabIndex）。 */
    const buildA11y = (): Record<string, unknown> => {
      const menuButton = pick('[data-testid="center-menu-button"]');
      const card = pick('[data-testid^="ont01-card-item-"]');
      return {
        topbarMenuButton: {
          rect: rectOf(menuButton),
          style: styleOf(menuButton, ["width", "height"]),
        },
        firstCard: {
          role: card?.getAttribute("role") ?? null,
          tabIndex: card?.getAttribute("tabindex") ?? null,
        },
      };
    };

    /**
     * 样板作用域（`theme/navSampleScope.ts`）的**变量生效情况**。
     *
     * CSS 自定义属性会继承 ⇒ 从顶栏元素读到的就是外壳根节点注入的那一份：
     * - 样板路由 + 浅色 ⇒ **作用域专属**变量有值（`active = true`）；
     * - **非样板路由** / **暗色模式** ⇒ 作用域专属变量未注入（空串）⇒ 组件回退到全局取值。
     *
     * ⚠️ 判定「作用域是否生效」只能看**作用域专属**变量：`--header-height` 与
     *    `--nav-rail-text` 是**全局 token**（样板作用域只是覆写它们的值），
     *    在任何路由上都有值 ⇒ 不能用来判定作用域是否生效。
     *
     * 这是「非样板路由 / 暗色模式零影响」的**直接证据**（而不是靠肉眼比对）。
     */
    const buildSampleScope = (): Record<string, unknown> => {
      const probe = topbar ?? document.documentElement;
      const computed = getComputedStyle(probe);
      const read = (name: string): string =>
        computed.getPropertyValue(name).trim();
      // 仅由样板作用域注入的变量（全局主题**没有**这些键 ⇒ 非样板路由 / 暗色模式为空串）。
      const scopeOnlyVars = [
        "--topbar-divider-color",
        "--nav-panel-title-color",
        "--card-name-color",
        "--page-title-color",
        "--nav-panel-title-font-size",
        "--card-name-font-size",
        "--card-body-font-size",
        "--card-aux-font-size",
        "--nav-published-color",
      ];
      // 全局 token（全局主题有键，样板作用域只是**覆写其值** ⇒ 任何路由上都有值）。
      const globalTokens = [
        "--header-height",
        "--nav-rail-text",
        "--page-title-font-size",
        "--nav-text-active",
      ];
      const scopeVars: Record<string, string> = {};
      for (const name of scopeOnlyVars) scopeVars[name] = read(name);
      const tokens: Record<string, string> = {};
      for (const name of globalTokens) tokens[name] = read(name);
      // 作用域生效的直接证据：外壳根节点上带着作用域变量的 **inline style**。
      const scopeHost = Array.from(
        document.querySelectorAll<HTMLElement>("[style]"),
      ).find((el) =>
        (el.getAttribute("style") ?? "").includes("--nav-panel-title-color"),
      );
      return {
        active: scopeHost !== undefined,
        scopeHostFound: scopeHost !== undefined,
        scopeVars,
        globalTokens: tokens,
      };
    };

    const gridStyle = grid ? getComputedStyle(grid) : null;
    const cardStyle = firstCard ? getComputedStyle(firstCard) : null;
    const cardRect = firstCard?.getBoundingClientRect() ?? null;
    const headerRect = pageHeader?.getBoundingClientRect() ?? null;
    const secondaryRect = secondary?.getBoundingClientRect() ?? null;

    return {
      topbar: {
        rect: rectOf(topbar),
        style: styleOf(topbar, [
          "height",
          "backgroundColor",
          "borderRadius",
          "boxShadow",
          "borderBottom",
        ]),
      },
      rail: {
        rect: rectOf(rail),
        style: styleOf(rail, ["width", "backgroundColor"]),
        activeItem: {
          rect: rectOf(railActive),
          style: styleOf(railActive, [
            "backgroundColor",
            "color",
            "borderRadius",
            "width",
            "height",
          ]),
          labelStyle: styleOf(railLabelOf(railActive), textProps),
        },
        normalItem: {
          style: styleOf(railNormal, ["backgroundColor", "color"]),
          labelStyle: styleOf(railLabelOf(railNormal), textProps),
        },
      },
      secondary: {
        rect: rectOf(secondary),
        style: styleOf(secondary, ["backgroundColor", "width"]),
        titleStyle: styleOf(secondaryTitle, textProps),
        titleText: (secondaryTitle?.textContent ?? "").trim(),
        groupLabelStyle: styleOf(groupLabel, textProps),
        activeLeafStyle: styleOf(activeLeaf, textProps),
        // 导航叶标签文案（DB label_key 字面量 ⇒ 不走 i18n）。
        activeLeafText: (activeLeaf?.textContent ?? "").trim(),
      },
      workspace: {
        rect: rectOf(workspace),
        scrollRect: rectOf(workspaceScroll),
        contentLeftGap:
          headerRect && secondaryRect
            ? Math.round((headerRect.left - secondaryRect.right) * 100) / 100
            : null,
        contentTopGap:
          headerRect && workspace
            ? Math.round(
                (headerRect.top - workspace.getBoundingClientRect().top) * 100,
              ) / 100
            : null,
      },
      pageHeader: {
        titleStyle: styleOf(pageTitle, textProps),
        // DEV-10：页标题**文案**实测（不只测样式）。
        titleText: (pageTitle?.textContent ?? "").trim(),
        rect: rectOf(pageHeader),
      },
      perspectiveSwitch: {
        secondaryCount: document.querySelectorAll('[data-testid="perspective-switch"]').length,
        pageCount: document.querySelectorAll(
          '[data-testid="nav05-perspective-switcher"]',
        ).length,
        secondaryRect: rectOf(perspectiveSwitch),
        pageRect: rectOf(pagePerspectiveSwitch),
      },
      search: buildSearch(),
      toolbar: buildToolbar(),
      toasts: buildToasts(),
      a11y: buildA11y(),
      sampleScope: buildSampleScope(),
      groupSections: buildGroupSections(),
      cards: {
        count: document.querySelectorAll('[data-testid^="ont01-card-item-"]').length,
        gridGap: gridStyle ? gridStyle.gap : null,
        gridColumns: gridStyle ? gridStyle.gridTemplateColumns : null,
        first: {
          rect: rectOf(firstCard),
          border: cardStyle?.border ?? null,
          borderColor: cardStyle?.borderColor ?? null,
          borderRadius: cardStyle?.borderRadius ?? null,
          boxShadow: cardStyle?.boxShadow ?? null,
          backgroundColor: cardStyle?.backgroundColor ?? null,
          topViewport:
            cardRect === null
              ? null
              : Math.round(cardRect.top * 100) / 100,
          topFromDocumentTop:
            cardRect === null
              ? null
              : Math.round((cardRect.top + window.scrollY) * 100) / 100,
        },
        nameStyle: styleOf(cardName, textProps),
        cardTypography: buildCardTypography(),
        // C01：逐卡片的图标类型（data-kind）⇒ 证明「按对象类型区分」不是只对第一张生效。
        iconKinds: Array.from(
          document.querySelectorAll('[data-testid^="ont01-card-icon-"]'),
        ).map((node) => ({
          code: (node.getAttribute("data-testid") ?? "").replace(
            "ont01-card-icon-",
            "",
          ),
          kind: node.getAttribute("data-kind"),
        })),
        statusTagStyle: styleOf(cardStatusTag, [
          "color",
          "backgroundColor",
          "borderColor",
          "fontSize",
        ]),
      },
    };
  });
}

/**
 * 指定业务对象码的**卡片级**实测（状态标签样式 + 责任文本 + 卡片是否渲染）。
 *
 * 通用 `measure()` 只测第一张卡片 ⇒ 判定点 39（真实已发布绿 #21966A）与
 * 40（真实责任人）需要按业务对象码取具体卡片。
 *
 * @param page 已打开业务对象页的页面。
 * @param codes 业务对象码列表（按传入顺序返回键）。
 * @returns `{ [code]: { cardPresent, statusText, statusTagStyle, responsibilityText, responsibilityRect } }`
 */
export async function measureCardsByCode(
  page: Page,
  codes: readonly string[],
): Promise<Record<string, Record<string, unknown>>> {
  const result = await page.evaluate((codeList) => {
    const styleOf = (
      el: Element | null,
      props: string[],
    ): Record<string, string> | null => {
      if (!el) return null;
      const computed = getComputedStyle(el);
      const out: Record<string, string> = {};
      for (const prop of props) {
        out[prop] = computed.getPropertyValue(
          prop.replace(/[A-Z]/g, (char) => `-${char.toLowerCase()}`),
        ).trim();
      }
      return out;
    };
    const rectOf = (el: Element | null): Record<string, number> | null =>
      el
        ? {
            width: Math.round(el.getBoundingClientRect().width * 100) / 100,
            height: Math.round(el.getBoundingClientRect().height * 100) / 100,
            top: Math.round(el.getBoundingClientRect().top * 100) / 100,
            left: Math.round(el.getBoundingClientRect().left * 100) / 100,
          }
        : null;
    const out: Record<string, Record<string, unknown>> = {};
    for (const code of codeList) {
      const card = document.querySelector(`[data-testid="ont01-card-item-${code}"]`);
      const statusHost = document.querySelector(
        `[data-testid="ont01-card-status-${code}"]`,
      );
      const statusTag =
        (statusHost?.querySelector(".ant-tag") as HTMLElement | null) ??
        (statusHost as HTMLElement | null);
      const responsibility = document.querySelector(
        `[data-testid="ont01-card-responsibility-${code}"]`,
      );
      // C01：责任部门 / 责任人各自独立一行。
      const department = document.querySelector(
        `[data-testid="ont01-card-department-${code}"]`,
      );
      const user = document.querySelector(
        `[data-testid="ont01-card-user-${code}"]`,
      );
      const icon = document.querySelector(`[data-testid="ont01-card-icon-${code}"]`);
      const link = document.querySelector(`[data-testid="ont01-link-${code}"]`);
      out[code] = {
        cardPresent: card !== null,
        statusText: statusTag?.textContent?.trim() ?? null,
        statusTagStyle: styleOf(statusTag, [
          "color",
          "backgroundColor",
          "borderColor",
          "fontSize",
          "fontWeight",
        ]),
        responsibilityText: responsibility?.textContent?.trim() ?? null,
        responsibilityRect: rectOf(responsibility),
        departmentText: department?.textContent?.trim() ?? null,
        userText: user?.textContent?.trim() ?? null,
        // C01：图标按对象类型区分；业务视角对象码**不渲染** ⇒ 锚点内只剩名称一个
        // <span> ⇒ 代码文本必须按「span 数 > 1 才取第二个」判定，否则会**把名称当代码**。
        iconKind: icon?.getAttribute("data-kind") ?? null,
        codeText: (() => {
          const spans = link
            ? Array.from(link.querySelectorAll(":scope > span"))
            : [];
          if (spans.length < 2) return null;
          return (spans[spans.length - 1]?.textContent ?? "").trim() || null;
        })(),
        linkSpanCount: link
          ? link.querySelectorAll(":scope > span").length
          : 0,
        linkText: link?.textContent?.trim() ?? null,
      };
    }
    return out;
  }, [...codes]);
  return result;
}
