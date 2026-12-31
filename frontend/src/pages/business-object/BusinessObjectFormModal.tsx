/** 业务对象的**新建 / 编辑弹窗**（分组 + 归属标注 + 前置禁用）。
 *
 * 《界面可用性与可理解性规范》落到本弹窗的三件事：
 *  - §3.1 / §3.2：字段按**用户心智**分组（标识 / 归属 / 本体 / 说明），
 *    每个输入项标明「归属：xxx」并写清「留空 = 什么」。
 *  - §2.4：后端拒绝前提**前置成禁用**（保存按钮在有阻塞项时是灰的），
 *    并把「为什么不能保存」逐条列出来 ⇒ 不许「填完才炸」。
 *  - §3.3：依赖显式 —— 附加数据域依赖主数据域、图标签由本体类自动派生。
 *
 * ⚠️ 表单实例由**页面**持有（`Form.useForm()`）并以 props 传入：
 *   页面在「编辑」点击时立刻回填 ⇒ 与既有行为一致（不引入挂载时序问题）。
 *
 * ── Q4-C02 补差（UI-V09 / 任务书 §2.2）──────────────────────────────
 * - **布局**：桌面**双列**（标识：代码|名称 / 归属：主域|附域 / 本体：头表类|图标签）、
 *   窄屏**单列**；说明整行。
 * - **取消保护**：字段被改过就取消 ⇒ 先弹「未保存确认」；未改过 ⇒ 直接关闭。
 *   文案复用既有 i18n 键（`appLayout.unsaved*`），**不改 i18n 文件**。
 */

import { useMemo, useState } from "react";
import {
  Alert,
  Col,
  Divider,
  Form,
  Input,
  Modal,
  Row,
  Select,
  Space,
  Typography,
} from "antd";
import type { FormInstance } from "antd";
import { useTranslation } from "../../i18n";
import type { BusinessObject } from "../../types/businessObject";
import type { DataDomain } from "../../types/dataDomain";
import type { OntologyClass } from "../../types/ontology";
import { useNarrowViewport } from "./useNarrowViewport";

const { Text } = Typography;

/** 与后端 `_validateBusinessObjectCodeFormat` 一致：大写字母 / 数字 / 下划线，1-20 字符。 */
const CODE_PATTERN = /^[A-Z0-9_]+$/;
const CODE_MAX_LENGTH = 20;

/** 弹窗提交的表单值。 */
export interface BusinessObjectFormValues {
  code?: string;
  name?: string;
  headerClassId?: number | null;
  primaryDomainId?: string;
  attachedDomainIds?: string[];
  graphLabel?: string | null;
  description?: string | null;
}

interface BusinessObjectFormModalProps {
  form: FormInstance<BusinessObjectFormValues>;
  open: boolean;
  /** 正在编辑的对象（null = 新建）。 */
  editing: BusinessObject | null;
  /** 本体类候选项。 */
  classes: OntologyClass[];
  /** 已启用的数据域。 */
  domains: DataDomain[];
  /** 已被其它业务对象占用的本体类 id → 占用方代码。 */
  occupiedByClassId: ReadonlyMap<number, string>;
  /** 其它业务对象已用的代码（新建时的重复检查）。 */
  existingCodes: ReadonlySet<string>;
  /** 参考清单（数据域 / 本体类）是否加载失败 ⇒ 此时不能保存。 */
  referenceLoadFailed: boolean;
  /**
   * 脏判定（Q4-C02 取消保护）：返回 true 时「取消」先弹未保存确认。
   * 缺省 = 永不拦（保持旧行为，调用方不传即零影响）。
   */
  isDirty?: () => boolean;
  onCancel: () => void;
  onSubmit: (values: BusinessObjectFormValues) => void;
}

/** 分组标题（用户心智：叫什么 / 归哪块 / 接哪一类 / 补充说明）。 */
function GroupTitle(props: { children: string }): JSX.Element {
  return (
    <Divider orientation="left" style={{ margin: "4px 0 8px" }}>
      <Text strong style={{ fontSize: 13 }}>
        {props.children}
      </Text>
    </Divider>
  );
}

/** 本体类 id ⇒ 可读名称（类名 + 中文别名）。
 *
 * ⚠️ 找不到时**不暴露内部数字 id**（`#12` 对一般用户没有意义）⇒ 回退成中文类别。
 */
function classNameOf(
  classes: readonly OntologyClass[],
  classId: number,
  fallbackLabel: string,
): string {
  const found = classes.find((c) => c.id === classId);
  if (!found) return fallbackLabel;
  return found.classAlias
    ? `${found.className}（${found.classAlias}）`
    : found.className;
}

export default function BusinessObjectFormModal(
  props: BusinessObjectFormModalProps,
): JSX.Element {
  const {
    form,
    open,
    editing,
    classes,
    domains,
    occupiedByClassId,
    existingCodes,
    referenceLoadFailed,
    isDirty,
    onCancel,
    onSubmit,
  } = props;
  const { t } = useTranslation();
  // Q4-C02：桌面双列 / 窄屏单列（断点口径与仓库统一，见 useNarrowViewport 注释）。
  const isNarrow = useNarrowViewport();
  // Q4-C02：取消保护 —— 字段改过就取消 ⇒ 先确认。
  const [confirmDiscard, setConfirmDiscard] = useState(false);

  /** 「归属：标识」这类标注（模块名可组合 ⇒ 中英各自本地化）。 */
  const moduleLabel = (moduleKey: "identity" | "ownership" | "ontology" | "note"): string =>
    t("businessObject.module.label", {
      module: t(`businessObject.module.${moduleKey}`),
    });

  const watchedCode = Form.useWatch("code", form);
  const watchedName = Form.useWatch("name", form);
  const watchedHeaderClassId = Form.useWatch("headerClassId", form);
  const watchedPrimaryDomainId = Form.useWatch("primaryDomainId", form);
  const watchedAttachedDomainIds = Form.useWatch("attachedDomainIds", form);

  const domainOptions = useMemo(
    () =>
      domains.map((d) => ({
        value: d.code,
        label: t("businessObject.placeholders.nameWithCode", {
          name: d.name,
          code: d.code,
        }),
      })),
    [domains, t],
  );

  // 本体类候选项：被别的业务对象占用的类**标出来并禁用**
  // （后端有唯一约束 ⇒ 选了必然 409，属于「填完才炸」，必须前置挡住）。
  const classOptions = useMemo(
    () =>
      classes.map((c) => {
        const occupiedBy = occupiedByClassId.get(c.id);
        const base = c.classAlias
          ? t("businessObject.placeholders.classWithAlias", {
              name: c.className,
              alias: c.classAlias,
            })
          : c.className;
        return {
          value: c.id,
          label: occupiedBy ? (
            <span>
              {base}
              <span style={{ marginLeft: 8, color: "#d48806" }}>
                {t("businessObject.placeholders.headerClassOccupied", {
                  code: occupiedBy,
                })}
              </span>
            </span>
          ) : (
            base
          ),
          disabled: occupiedBy !== undefined,
          data: c,
        };
      }),
    [classes, occupiedByClassId, t],
  );

  const filterClassOption = (input: string, option?: { data?: OntologyClass }) => {
    const cls = option?.data;
    if (!cls) return false;
    const needle = input.trim().toLowerCase();
    if (!needle) return true;
    return (
      (cls.className ?? "").toLowerCase().includes(needle) ||
      (cls.classAlias ?? "").toLowerCase().includes(needle)
    );
  };

  const classNameOfById = (classId: number): string =>
    classNameOf(classes, classId, t("businessObject.identifiers.graphLabel"));

  /** **阻塞项**：与后端该动作的拒绝前提一一对应（缺一不可）。 */
  const blockers = useMemo(() => {
    const list: string[] = [];
    if (referenceLoadFailed) {
      list.push(t("businessObject.referenceLoadFailed"));
    }
    const code = (watchedCode ?? "").trim();
    if (!code) {
      list.push(t("businessObject.blockers.codeRequired"));
    } else if (!CODE_PATTERN.test(code) || code.length > CODE_MAX_LENGTH) {
      list.push(t("businessObject.blockers.codeFormat"));
    } else if (existingCodes.has(code)) {
      list.push(t("businessObject.blockers.codeDuplicate", { code }));
    }
    if (!(watchedName ?? "").trim()) {
      list.push(t("businessObject.blockers.nameRequired"));
    }
    if (!watchedPrimaryDomainId) {
      list.push(t("businessObject.blockers.domainRequired"));
    }
    if (
      watchedPrimaryDomainId &&
      (watchedAttachedDomainIds ?? []).includes(watchedPrimaryDomainId)
    ) {
      list.push(t("businessObject.blockers.attachedEqualsPrimary"));
    }
    if (watchedHeaderClassId != null) {
      const owner = occupiedByClassId.get(watchedHeaderClassId);
      if (owner) {
        list.push(
          t("businessObject.blockers.headerClassOccupied", {
            className: classNameOfById(watchedHeaderClassId),
            owner,
          }),
        );
      }
    }
    return list;
  }, [
    watchedCode,
    watchedName,
    watchedHeaderClassId,
    watchedPrimaryDomainId,
    watchedAttachedDomainIds,
    occupiedByClassId,
    existingCodes,
    referenceLoadFailed,
    classes,
    t,
  ]);

  const handleOk = async () => {
    let values: BusinessObjectFormValues;
    try {
      values = await form.validateFields();
    } catch {
      // antd 校验失败：字段下方已显示红色提示，无需再弹窗
      return;
    }
    onSubmit(values);
  };

  /**
   * Q4-C02 取消保护：字段被改过 ⇒ 先问「是否放弃未保存的修改」；
   * 没改过 ⇒ 直接关（旧行为不变）。
   */
  const handleCancel = (): void => {
    if (isDirty?.()) {
      setConfirmDiscard(true);
      return;
    }
    onCancel();
  };

  /** 确认放弃 ⇒ 关弹窗（字段重置由页面在 onCancel 里做）。 */
  const handleConfirmDiscard = (): void => {
    setConfirmDiscard(false);
    onCancel();
  };

  // ── 字段定义（Q4-C02：抽出以便桌面双列 / 窄屏单列复用同一份定义）──
  const codeField = (
    <Form.Item
      name="code"
      label={t("businessObject.columns.code")}
      tooltip={t("businessObject.colHint.code")}
      extra={t("businessObject.fieldHint.code", { module: moduleLabel("identity") })}
      rules={[
        { required: true },
        {
          pattern: CODE_PATTERN,
          message: t("businessObject.validation.codeFormat"),
        },
        { max: CODE_MAX_LENGTH },
      ]}
    >
      {editing ? (
        <Input disabled />
      ) : (
        <Input
          placeholder={t("businessObject.placeholders.codeNew")}
          maxLength={CODE_MAX_LENGTH}
        />
      )}
    </Form.Item>
  );

  const nameField = (
    <Form.Item
      name="name"
      label={t("businessObject.columns.name")}
      tooltip={t("businessObject.colHint.name")}
      extra={t("businessObject.fieldHint.name", { module: moduleLabel("identity") })}
      rules={[{ required: true }]}
    >
      <Input maxLength={100} />
    </Form.Item>
  );

  const primaryDomainField = (
    <Form.Item
      name="primaryDomainId"
      label={t("businessObject.columns.primaryDomain")}
      tooltip={t("businessObject.colHint.primaryDomain")}
      extra={t("businessObject.fieldHint.primaryDomain", { module: moduleLabel("ownership") })}
      rules={[{ required: true }]}
    >
      <Select
        showSearch
        optionFilterProp="label"
        placeholder={t("businessObject.placeholders.selectPrimaryDomain")}
        options={domainOptions}
        notFoundContent={t("businessObject.placeholders.noDomain")}
        onChange={() => {
          // 主域变更后，附域里等于新主域的项立即失效（依赖显式）
          const primary = form.getFieldValue("primaryDomainId");
          const attached: string[] =
            form.getFieldValue("attachedDomainIds") ?? [];
          if (primary && attached.includes(primary)) {
            form.setFieldsValue({
              attachedDomainIds: attached.filter((d) => d !== primary),
            });
          }
        }}
      />
    </Form.Item>
  );

  const attachedDomainsField = (
    <Form.Item
      name="attachedDomainIds"
      label={t("businessObject.columns.attachedDomains")}
      tooltip={t("businessObject.colHint.attachedDomains")}
      extra={t("businessObject.fieldHint.attachedDomains", { module: moduleLabel("ownership") })}
      rules={[
        {
          // 与后端 _assertAttachedNotPrimary 同规则的前端镜像（提前拦截，免等 409）
          validator: async (_rule, value: string[] | undefined) => {
            const primary = form.getFieldValue("primaryDomainId");
            if (primary && value?.includes(primary)) {
              throw new Error(
                t("businessObject.validation.attachedEqualsPrimary"),
              );
            }
          },
        },
      ]}
    >
      <Select
        mode="multiple"
        allowClear
        showSearch
        optionFilterProp="label"
        placeholder={t("businessObject.placeholders.selectAttachedDomains")}
        options={domainOptions}
        notFoundContent={t("businessObject.placeholders.noDomain")}
      />
    </Form.Item>
  );

  const headerClassField = (
    <Form.Item
      name="headerClassId"
      label={t("businessObject.columns.headerClassId")}
      tooltip={t("businessObject.tooltips.headerClassId")}
      extra={t("businessObject.fieldHint.headerClassId", { module: moduleLabel("ontology") })}
    >
      <Select
        allowClear
        showSearch
        placeholder={t("businessObject.placeholders.selectHeaderClass")}
        options={classOptions}
        filterOption={filterClassOption}
        optionFilterProp="label"
        notFoundContent={t("businessObject.placeholders.noClass")}
        onChange={(_value, option) => {
          const cls = (option as { data?: OntologyClass } | undefined)?.data;
          // 选本体类 → 自动派生 graphLabel；清空 → 同步清空 graphLabel
          form.setFieldsValue({ graphLabel: cls?.className ?? undefined });
        }}
      />
    </Form.Item>
  );

  const graphLabelField = (
    <Form.Item
      name="graphLabel"
      label={t("businessObject.columns.graphLabel")}
      tooltip={t("businessObject.colHint.graphLabel")}
      extra={t("businessObject.fieldHint.graphLabel", { module: moduleLabel("ontology") })}
    >
      <Input
        disabled
        placeholder={t("businessObject.placeholders.graphLabelAuto")}
      />
    </Form.Item>
  );

  const descriptionField = (
    <Form.Item
      name="description"
      label={t("businessObject.columns.description")}
      tooltip={t("businessObject.colHint.description")}
      extra={t("businessObject.fieldHint.description", { module: moduleLabel("note") })}
    >
      <Input.TextArea rows={3} maxLength={4000} />
    </Form.Item>
  );

  return (
    <>
    <Modal
      open={open}
      title={
        editing
          ? t("businessObject.modal.editTitle")
          : t("businessObject.modal.createTitle")
      }
      onCancel={handleCancel}
      onOk={handleOk}
      okText={t("common.save")}
      cancelText={t("common.cancel")}
      // ⚠️ 前置禁用：有阻塞项时**不许提交**（§2.4「不许填完才炸」）。
      //    title 给原生提示，说明这个动作做了什么、有没有不可逆后果。
      okButtonProps={{
        disabled: blockers.length > 0,
        title: t("businessObject.actionHint.save"),
      }}
      width={640}
    >
      <Alert
        type="info"
        showIcon
        message={t("businessObject.modal.scopeHint")}
        description={t("businessObject.actionHint.save")}
        style={{ marginBottom: 8 }}
      />
      {blockers.length > 0 ? (
        <Alert
          type="warning"
          showIcon
          message={t("businessObject.blockers.title")}
          description={
            <Space direction="vertical" size={0}>
              {blockers.map((item) => (
                <Text key={item}>{item}</Text>
              ))}
            </Space>
          }
          style={{ marginBottom: 8 }}
        />
      ) : null}
      <Form form={form} layout="vertical">
        <GroupTitle>{t("businessObject.groups.identity")}</GroupTitle>
        {isNarrow ? (
          <>
            {codeField}
            {nameField}
          </>
        ) : (
          <Row gutter={16}>
            <Col span={12}>{codeField}</Col>
            <Col span={12}>{nameField}</Col>
          </Row>
        )}

        <GroupTitle>{t("businessObject.groups.ownership")}</GroupTitle>
        {isNarrow ? (
          <>
            {primaryDomainField}
            {attachedDomainsField}
          </>
        ) : (
          <Row gutter={16}>
            <Col span={12}>{primaryDomainField}</Col>
            <Col span={12}>{attachedDomainsField}</Col>
          </Row>
        )}

        <GroupTitle>{t("businessObject.groups.ontology")}</GroupTitle>
        {isNarrow ? (
          <>
            {headerClassField}
            {graphLabelField}
          </>
        ) : (
          <Row gutter={16}>
            <Col span={12}>{headerClassField}</Col>
            <Col span={12}>{graphLabelField}</Col>
          </Row>
        )}

        <GroupTitle>{t("businessObject.groups.note")}</GroupTitle>
        {descriptionField}
      </Form>
    </Modal>

    {/* Q4-C02 取消保护：字段改过就取消 ⇒ 先确认（文案复用既有 i18n 键，不改 i18n 文件）。 */}
    <Modal
      open={confirmDiscard}
      title={t("appLayout.unsavedTitle")}
      okText={t("appLayout.unsavedOk")}
      cancelText={t("appLayout.unsavedCancel")}
      onOk={handleConfirmDiscard}
      onCancel={() => setConfirmDiscard(false)}
      destroyOnHidden
    >
      <p>{t("appLayout.unsavedContent")}</p>
    </Modal>
    </>
  );
}
