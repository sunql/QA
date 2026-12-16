/**
 * 对象工作台 —— 建模向导（ONT-02.T05）。
 *
 * 步骤：查重 → 确认域 → 绑定 → 补字段和来源 → 校验 → 转送审。
 *
 * **不新建审批面**：本体表没有草稿/生效版分离，也没有启用的审批工作流
 * （`ENABLE_WORKFLOW` 默认关）⇒ 「转送审」= 复用**既有受控维护能力**
 * （`POST /business-objects` + `POST /ontology/classes` + `POST /ontology/properties`）
 * 落库，并给出受控入口跳转链接；审核/发布仍由原本体入口承担。
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Alert,
  App,
  Button,
  Descriptions,
  Form,
  Input,
  Modal,
  Select,
  Space,
  Steps,
  Table,
  Tag,
} from "antd";
import { useTranslation } from "../../i18n";
import { checkObjectModeling } from "../../api/objectWorkbench";
import { createBusinessObject } from "../../api/businessObject";
import {
  createClass,
  createProperty,
  listClasses,
  listPropertiesByClass,
} from "../../api/ontology";
import { listDataDomains } from "../../api/dataDomain";
import type { DataDomain } from "../../types/dataDomain";
import type { OntologyClass, OntologyProperty } from "../../types/ontology";
import type { ObjectModelingCheck } from "../../types/objectWorkbench";

/** 向导暂存的一条字段定义。 */
export interface WizardField {
  key: string;
  propertyName: string;
  propertyAlias: string;
  dataType: string;
  sourceColumn: string;
  unit: string;
}

const DATA_TYPE_OPTIONS = ["STRING", "INT", "DECIMAL", "DATETIME", "BOOLEAN"];

export interface ObjectModelingWizardProps {
  open: boolean;
  onClose: () => void;
  onCreated: (code: string) => void;
}

export default function ObjectModelingWizard({
  open,
  onClose,
  onCreated,
}: ObjectModelingWizardProps) {
  const { t } = useTranslation();
  const { message } = App.useApp();
  const [step, setStep] = useState(0);
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [className, setClassName] = useState("");
  const [bindMode, setBindMode] = useState<"new" | "existing">("new");
  const [selectedClassId, setSelectedClassId] = useState<number | null>(null);
  const [domainId, setDomainId] = useState<string>("");
  const [fields, setFields] = useState<WizardField[]>([]);
  const [check, setCheck] = useState<ObjectModelingCheck | null>(null);
  const [domains, setDomains] = useState<DataDomain[]>([]);
  const [classes, setClasses] = useState<OntologyClass[]>([]);
  const [busy, setBusy] = useState(false);
  const [issues, setIssues] = useState<string[]>([]);
  const [createdCode, setCreatedCode] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setStep(0);
    setCode("");
    setName("");
    setClassName("");
    setBindMode("new");
    setSelectedClassId(null);
    setDomainId("");
    setFields([]);
    setCheck(null);
    setIssues([]);
    setCreatedCode(null);
    void listDataDomains(true).then(setDomains).catch(() => setDomains([]));
    void listClasses().then(setClasses).catch(() => setClasses([]));
  }, [open]);

  // 类选项：**类名（别名）+ 数据表**都显示出来 —— 此前只有 `类名（别名）`，
  // 下拉框又窄 ⇒ 类名看不全（选中后才看全，2026-12-15 本地反馈）。
  const classOptions = useMemo(
    () =>
      classes.map((cls) => ({
        value: cls.id,
        label: cls.classAlias ? `${cls.className}（${cls.classAlias}）` : cls.className,
        // 下拉里的补充信息（数据表）用次要样式单独一行
        title: cls.sourceTable ?? undefined,
      })),
    [classes],
  );

  /** 已选本体类的**已有字段**（绑定已有类时先展示，再让用户补新的）。 */
  const [existingClassFields, setExistingClassFields] = useState<OntologyProperty[]>([]);

  useEffect(() => {
    if (bindMode !== "existing" || selectedClassId == null) {
      setExistingClassFields([]);
      return;
    }
    let cancelled = false;
    void listPropertiesByClass(selectedClassId)
      .then((rows) => {
        if (!cancelled) setExistingClassFields(rows);
      })
      .catch(() => {
        if (!cancelled) setExistingClassFields([]);
      });
    return () => {
      cancelled = true;
    };
  }, [bindMode, selectedClassId]);

  /** 查重：有重名 ⇒ 停在第 1 步并展示提醒（可一键采用建议代码）；无重名 ⇒ 进入下一步。 */
  const runDuplicateCheck = useCallback(async (): Promise<boolean> => {
    setBusy(true);
    try {
      const result = await checkObjectModeling({
        code: code.trim() || undefined,
        className: bindMode === "new" ? className.trim() || undefined : undefined,
      });
      setCheck(result);
      const hasDuplicate =
        result.duplicateCodes.length > 0 || result.duplicateClassNames.length > 0;
      if (!hasDuplicate) setStep(1);
      return !hasDuplicate;
    } catch (cause: unknown) {
      setCheck(null);
      void message.error(
        t("objectWorkbench.wizard.checkFailed", {
          detail: cause instanceof Error ? cause.message : String(cause),
        }),
      );
      return false;
    } finally {
      setBusy(false);
    }
  }, [bindMode, className, code, message, t]);

  const validate = useCallback((): string[] => {
    const problems: string[] = [];
    if (!/^[A-Z0-9_]{1,20}$/.test(code.trim())) {
      problems.push(t("objectWorkbench.wizard.issueCodeFormat"));
    }
    if (!name.trim()) problems.push(t("objectWorkbench.wizard.issueName"));
    if (!domainId) problems.push(t("objectWorkbench.wizard.issueDomain"));
    if (bindMode === "new" && !className.trim()) {
      problems.push(t("objectWorkbench.wizard.issueClassName"));
    }
    if (bindMode === "existing" && selectedClassId == null) {
      problems.push(t("objectWorkbench.wizard.issueBind"));
    }
    if (fields.length === 0) problems.push(t("objectWorkbench.wizard.issueFields"));
    // ⚠️ 字段名非空：留空会被后端 min_length=1 拒（422），前端先拦并说清
    if (fields.some((field) => !field.propertyName.trim())) {
      problems.push(t("objectWorkbench.wizard.issueFieldName"));
    }
    const names = fields.map((f) => f.propertyName.trim()).filter(Boolean);
    if (new Set(names).size !== names.length) {
      problems.push(t("objectWorkbench.wizard.issueDuplicateField"));
    }
    return problems;
  }, [bindMode, className, code, domainId, fields, name, selectedClassId, t]);

  const submitModeling = useCallback(async () => {
    setBusy(true);
    try {
      let headerClassId = selectedClassId;
      let graphLabel: string | undefined;
      if (bindMode === "new") {
        const created = await createClass({
          className: className.trim(),
          classAlias: name.trim() || undefined,
        });
        headerClassId = created.id;
        graphLabel = created.className;
        for (const field of fields) {
          await createProperty({
            classId: created.id,
            propertyName: field.propertyName.trim(),
            propertyAlias: field.propertyAlias.trim() || undefined,
            dataType: field.dataType,
            sourceColumn: field.sourceColumn.trim() || undefined,
            unit: field.unit.trim() || undefined,
          });
        }
      } else {
        const selected = classes.find((cls) => cls.id === selectedClassId);
        graphLabel = selected?.className;
        for (const field of fields) {
          await createProperty({
            classId: selectedClassId as number,
            propertyName: field.propertyName.trim(),
            propertyAlias: field.propertyAlias.trim() || undefined,
            dataType: field.dataType,
            sourceColumn: field.sourceColumn.trim() || undefined,
            unit: field.unit.trim() || undefined,
          });
        }
      }
      await createBusinessObject({
        code: code.trim(),
        name: name.trim(),
        headerClassId: headerClassId ?? null,
        primaryDomainId: domainId,
        graphLabel: graphLabel ?? null,
        description: name.trim(),
      });
      setCreatedCode(code.trim());
      void message.success(t("objectWorkbench.wizard.created"));
      onCreated(code.trim());
    } catch (cause: unknown) {
      void message.error(
        t("objectWorkbench.wizard.submitFailed", {
          detail: cause instanceof Error ? cause.message : String(cause),
        }),
      );
    } finally {
      setBusy(false);
    }
  }, [
    bindMode,
    classes,
    className,
    code,
    domainId,
    fields,
    message,
    name,
    onCreated,
    selectedClassId,
    t,
  ]);

  const next = () => {
    if (step === 0) {
      void runDuplicateCheck();
      return;
    }
    if (step === 3) {
      // 进入「校验」步骤时计算问题清单（展示给用户）。
      setIssues(validate());
      setStep(4);
      return;
    }
    if (step === 4) {
      // 校验未通过 ⇒ 不允许进入「转送审」。
      if (issues.length > 0) return;
      setStep(5);
      return;
    }
    setStep((current) => current + 1);
  };

  const steps = [
    { title: t("objectWorkbench.wizard.stepDuplicate") },
    { title: t("objectWorkbench.wizard.stepDomain") },
    { title: t("objectWorkbench.wizard.stepBind") },
    { title: t("objectWorkbench.wizard.stepFields") },
    { title: t("objectWorkbench.wizard.stepValidate") },
    { title: t("objectWorkbench.wizard.stepSubmit") },
  ];

  const renderStep = () => {
    if (step === 0) {
      return (
        <Space direction="vertical" style={{ width: "100%" }} size={12}>
          <Form.Item label={t("objectWorkbench.wizard.code")} required>
            <Input
              value={code}
              onChange={(event) => setCode(event.target.value)}
              placeholder={t("objectWorkbench.wizard.codePlaceholder")}
              aria-label={t("objectWorkbench.wizard.code")}
            />
          </Form.Item>
          <Form.Item label={t("objectWorkbench.wizard.name")} required>
            <Input
              value={name}
              onChange={(event) => setName(event.target.value)}
              aria-label={t("objectWorkbench.wizard.name")}
            />
          </Form.Item>
          {check && (check.duplicateCodes.length > 0 || check.duplicateClassNames.length > 0) ? (
            <Alert
              type="warning"
              showIcon
              message={t("objectWorkbench.wizard.duplicateWarning")}
              description={
                <Space direction="vertical" size={4}>
                  {check.duplicateCodes.map((item) => (
                    <Tag key={item} color="orange">
                      {item}
                    </Tag>
                  ))}
                  {check.duplicateClassNames.map((item) => (
                    <Tag key={item} color="orange">
                      {item}
                    </Tag>
                  ))}
                  {check.suggestedCode ? (
                    <Button
                      size="small"
                      onClick={() => setCode(check.suggestedCode as string)}
                    >
                      {t("objectWorkbench.wizard.useSuggested", {
                        code: check.suggestedCode,
                      })}
                    </Button>
                  ) : null}
                </Space>
              }
            />
          ) : null}
        </Space>
      );
    }
    if (step === 1) {
      return (
        <Form.Item label={t("objectWorkbench.wizard.primaryDomain")} required>
          <Select
            value={domainId || undefined}
            onChange={(value) => setDomainId(value)}
            options={domains.map((domain) => ({
              value: domain.code,
              label: `${domain.name}（${domain.code}）`,
            }))}
            aria-label={t("objectWorkbench.wizard.primaryDomain")}
          />
        </Form.Item>
      );
    }
    if (step === 2) {
      return (
        <Space direction="vertical" style={{ width: "100%" }} size={12}>
          <Select
            value={bindMode}
            onChange={(value) => setBindMode(value)}
            options={[
              { value: "new", label: t("objectWorkbench.wizard.bindNew") },
              { value: "existing", label: t("objectWorkbench.wizard.bindExisting") },
            ]}
            aria-label={t("objectWorkbench.wizard.bindMode")}
          />
          {bindMode === "new" ? (
            <Form.Item label={t("objectWorkbench.wizard.className")} required>
              <Input
                value={className}
                onChange={(event) => setClassName(event.target.value)}
                aria-label={t("objectWorkbench.wizard.className")}
              />
            </Form.Item>
          ) : (
            <Select
              value={selectedClassId ?? undefined}
              onChange={(value) => setSelectedClassId(value)}
              options={classOptions}
              placeholder={t("objectWorkbench.wizard.bindPlaceholder")}
              aria-label={t("objectWorkbench.wizard.bindPlaceholder")}
              // 下拉与选中值都要能看全类名（此前窄框 + 省略 ⇒ 看不全）
              style={{ width: "100%", minWidth: 320 }}
              popupMatchSelectWidth={false}
              optionRender={(option) => {
                const meta = classOptions.find((item) => item.value === option.value);
                return (
                  <div style={{ display: "flex", flexDirection: "column" }}>
                    <span>{option.label}</span>
                    {meta?.title ? (
                      <span style={{ fontSize: 12, opacity: 0.65 }}>{meta.title}</span>
                    ) : null}
                  </div>
                );
              }}
            />
          )}
        </Space>
      );
    }
    if (step === 3) {
      return (
        <Space direction="vertical" style={{ width: "100%" }} size={8}>
          {/* 绑定已有本体类 ⇒ 先把它**已有字段**列出来（只读），
              再在下方手工逐个补新字段（2026-12-15 本地反馈）。 */}
          {existingClassFields.length > 0 ? (
            <div>
              <div style={{ fontSize: 12, opacity: 0.7, marginBottom: 4 }}>
                {t("objectWorkbench.wizard.existingFields")}
              </div>
              <Table
                size="small"
                rowKey={(row: { id: number }) => String(row.id)}
                pagination={false}
                dataSource={existingClassFields}
                columns={[
                  {
                    title: t("objectWorkbench.wizard.fieldName"),
                    dataIndex: "propertyName",
                  },
                  {
                    title: t("objectWorkbench.wizard.fieldAlias"),
                    dataIndex: "propertyAlias",
                  },
                  {
                    title: t("objectWorkbench.wizard.fieldType"),
                    dataIndex: "dataType",
                  },
                  {
                    title: t("objectWorkbench.wizard.fieldSource"),
                    dataIndex: "sourceColumn",
                  },
                ]}
              />
            </div>
          ) : null}
          <Button
            onClick={() =>
              setFields((current) => [
                ...current,
                {
                  key: `f${current.length + 1}-${Date.now()}`,
                  propertyName: "",
                  propertyAlias: "",
                  dataType: "STRING",
                  sourceColumn: "",
                  unit: "",
                },
              ])
            }
          >
            {t("objectWorkbench.wizard.addField")}
          </Button>
          <Table
            size="small"
            rowKey="key"
            pagination={false}
            dataSource={fields}
            columns={[
              {
                title: t("objectWorkbench.wizard.fieldName"),
                dataIndex: "propertyName",
                render: (value: string, row) => (
                  <Input
                    value={value}
                    aria-label={t("objectWorkbench.wizard.fieldName")}
                    onChange={(event) =>
                      setFields((current) =>
                        current.map((item) =>
                          item.key === row.key
                            ? { ...item, propertyName: event.target.value }
                            : item,
                        ),
                      )
                    }
                  />
                ),
              },
              {
                title: t("objectWorkbench.wizard.fieldAlias"),
                dataIndex: "propertyAlias",
                render: (value: string, row) => (
                  <Input
                    value={value}
                    aria-label={t("objectWorkbench.wizard.fieldAlias")}
                    onChange={(event) =>
                      setFields((current) =>
                        current.map((item) =>
                          item.key === row.key
                            ? { ...item, propertyAlias: event.target.value }
                            : item,
                        ),
                      )
                    }
                  />
                ),
              },
              {
                title: t("objectWorkbench.wizard.fieldType"),
                dataIndex: "dataType",
                render: (value: string, row) => (
                  <Select
                    value={value}
                    style={{ width: 120 }}
                    aria-label={t("objectWorkbench.wizard.fieldType")}
                    options={DATA_TYPE_OPTIONS.map((item) => ({ value: item, label: item }))}
                    onChange={(nextType) =>
                      setFields((current) =>
                        current.map((item) =>
                          item.key === row.key ? { ...item, dataType: nextType } : item,
                        ),
                      )
                    }
                  />
                ),
              },
              {
                title: t("objectWorkbench.wizard.fieldSource"),
                dataIndex: "sourceColumn",
                render: (value: string, row) => (
                  <Input
                    value={value}
                    aria-label={t("objectWorkbench.wizard.fieldSource")}
                    onChange={(event) =>
                      setFields((current) =>
                        current.map((item) =>
                          item.key === row.key
                            ? { ...item, sourceColumn: event.target.value }
                            : item,
                        ),
                      )
                    }
                  />
                ),
              },
              {
                title: t("objectWorkbench.wizard.fieldUnit"),
                dataIndex: "unit",
                render: (value: string, row) => (
                  <Input
                    value={value}
                    aria-label={t("objectWorkbench.wizard.fieldUnit")}
                    onChange={(event) =>
                      setFields((current) =>
                        current.map((item) =>
                          item.key === row.key ? { ...item, unit: event.target.value } : item,
                        ),
                      )
                    }
                  />
                ),
              },
            ]}
          />
        </Space>
      );
    }
    if (step === 4) {
      const problems = issues;
      return (
        <Space direction="vertical" style={{ width: "100%" }} size={8}>
          {problems.length === 0 ? (
            <Alert type="success" showIcon message={t("objectWorkbench.wizard.validateOk")} />
          ) : (
            <Alert
              type="error"
              showIcon
              message={t("objectWorkbench.wizard.validateFailed")}
              description={
                <ul style={{ margin: 0, paddingLeft: 18 }}>
                  {problems.map((problem) => (
                    <li key={problem}>{problem}</li>
                  ))}
                </ul>
              }
            />
          )}
        </Space>
      );
    }
    const boundClassName =
      bindMode === "new"
        ? className
        : (classes.find((cls) => cls.id === selectedClassId)?.className ?? "");
    return (
      <Space direction="vertical" style={{ width: "100%" }} size={8}>
        <Descriptions
          size="small"
          column={1}
          items={[
            {
              key: "code",
              label: t("objectWorkbench.wizard.code"),
              children: code,
            },
            {
              key: "name",
              label: t("objectWorkbench.wizard.name"),
              children: name,
            },
            {
              key: "domain",
              label: t("objectWorkbench.wizard.primaryDomain"),
              children: domainId,
            },
            {
              key: "class",
              label: t("objectWorkbench.wizard.className"),
              children: boundClassName || t("common.dash"),
            },
            {
              key: "fields",
              label: t("objectWorkbench.wizard.stepFields"),
              children: fields
                .map((field) => field.propertyName.trim())
                .filter(Boolean)
                .join("、") || t("common.dash"),
            },
          ]}
        />
        {createdCode ? (
          <Alert
            type="success"
            showIcon
            message={t("objectWorkbench.wizard.created")}
            description={createdCode}
          />
        ) : (
          <Alert
            type="info"
            showIcon
            message={t("objectWorkbench.wizard.submitHint")}
          />
        )}
      </Space>
    );
  };

  return (
    <Modal
      open={open}
      title={t("objectWorkbench.wizard.title")}
      onCancel={onClose}
      width={860}
      footer={
        <Space>
          <Button onClick={onClose}>{t("common.cancel")}</Button>
          {step > 0 && step < 5 ? (
            <Button onClick={() => setStep((current) => current - 1)}>
              {t("objectWorkbench.wizard.previous")}
            </Button>
          ) : null}
          {step < 5 ? (
            <Button type="primary" onClick={next} loading={busy}>
              {t("objectWorkbench.wizard.next")}
            </Button>
          ) : (
            <Button
              type="primary"
              loading={busy}
              disabled={issues.length > 0 || createdCode != null}
              onClick={() => void submitModeling()}
            >
              {t("objectWorkbench.wizard.submit")}
            </Button>
          )}
        </Space>
      }
    >
      <Steps
        size="small"
        current={step}
        items={steps.map((item) => ({ title: item.title }))}
        style={{ marginBottom: 16 }}
      />
      {renderStep()}
    </Modal>
  );
}
