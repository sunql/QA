/** 字典配置页（2026-12-02 通用分页 + 文档类型字典批次 Task 6）。
 *
 * 顶部：字典类型页签（当前仅 DOCUMENT_TYPE）+ 刷新 + 新增（admin）。
 * 主体：Table 列出该类型的字典项，列含 itemCode / itemName / sortOrder /
 *       enabled(Switch) / remark / 操作（编辑、删除）。
 * 分页：接入仓库通用分页模板 `useTablePagination`（守卫
 *       `frontend/src/tests/listPaginationTemplate.test.ts`）。
 * 权限：读=登录用户；写（新增/编辑/删除/翻 enabled）=admin，非 admin 只读。
 * 错误：loadFailed（列表）/ saveFailed（写操作，409 分流到 duplicateCode）。
 */
import { useCallback, useEffect, useRef, useState } from "react";
import {
  Button,
  Form,
  Input,
  InputNumber,
  Modal,
  Popconfirm,
  Space,
  Switch,
  Table,
  Tabs,
  message,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { useTranslation } from "react-i18next";
import { useAuthStore } from "../stores/authStore";
import { useTablePagination } from "../utils/useTablePagination";
import PageHeader from "../components/layout/PageHeader";
import {
  listDictionaryItems,
  createDictionaryItem,
  updateDictionaryItem,
  deleteDictionaryItem,
} from "../api/dictionaries";
import type {
  DictionaryItem,
  DictionaryItemUpdatePayload,
} from "../api/dictionaries";

const { TextArea } = Input;

/** 当前字典类型清单（后续类型从 API 拉取后扩展此数组）。 */
const DICT_TYPES: readonly string[] = ["DOCUMENT_TYPE"];

interface DictionaryFormValues {
  itemCode?: string;
  itemName?: string;
  sortOrder?: number;
  remark?: string | null;
}

export default function DictionaryConfigPage(): JSX.Element {
  const { t } = useTranslation();
  const user = useAuthStore((s) => s.user);
  const isAdmin = (user?.roles ?? []).includes("admin");
  const { pagination } = useTablePagination();
  const [items, setItems] = useState<DictionaryItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [activeType, setActiveType] = useState<string>(DICT_TYPES[0] ?? "");
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState<DictionaryItem | null>(null);
  const [form] = Form.useForm();
  // 弹窗 destroyOnHidden 下，Modal 关闭态时 Form 未挂载，直接 setFieldsValue
  // 真机会触发 "useForm is not connected" 警告且回填可能被丢弃（jsdom 不复现）。
  // 与 OntologyPropertyAdminPage / ClassTab 同款：把写值时机挪到 Modal.afterOpenChange(true)。
  const pendingFormValues = useRef<DictionaryFormValues | null>(null);

  const fetchList = useCallback(
    async (dictType: string) => {
      setLoading(true);
      try {
        // 配置页拿全量（含禁用项）——否则禁用后行从列表消失、无法重新启用（终审 I1）。
      // 后端对非 admin 仍只回启用项，下拉消费方（useDictionaryItems）不传该参数。
      setItems(await listDictionaryItems(dictType, { includeDisabled: true }));
      } catch (e) {
        const err = e as Error & { message?: string };
        message.error(
          t("dictionaryConfig.loadFailed") + ": " + (err.message ?? String(e)),
        );
      } finally {
        setLoading(false);
      }
    },
    [t],
  );

  useEffect(() => {
    void fetchList(activeType);
  }, [fetchList, activeType]);

  const onCreate = () => {
    // 清掉可能残留的编辑回填值（对齐 ClassTab 先例）：若上一次编辑在开启动画
    // 完成前被取消（afterOpenChange(true) 未消费 ref），残留值会污染新建表单。
    pendingFormValues.current = null;
    setEditing(null);
    form.resetFields();
    setModalOpen(true);
  };

  const onEdit = (rec: DictionaryItem) => {
    setEditing(rec);
    // 回填现有备注：硬编码空串避免「保存成功后重开仍显示旧值」的误判
    pendingFormValues.current = {
      itemCode: rec.itemCode,
      itemName: rec.itemName,
      sortOrder: rec.sortOrder,
      remark: rec.remark ?? "",
    };
    setModalOpen(true);
  };

  // 关闭路径统一清理（对齐 OntologyPropertyAdminPage.closeModal 先例）：
  // 取消或提交成功后都清掉 pendingFormValues，避免陈旧回填值跨弹窗留存。
  const closeModal = () => {
    setModalOpen(false);
    setEditing(null);
    pendingFormValues.current = null;
  };

  const onSubmit = async (values: DictionaryFormValues) => {
    try {
      if (editing) {
        const payload: DictionaryItemUpdatePayload = {
          itemName: values.itemName,
          sortOrder: values.sortOrder,
          remark: values.remark ?? null,
        };
        await updateDictionaryItem(editing.id, payload);
        message.success(t("dictionaryConfig.updated"));
      } else {
        await createDictionaryItem(activeType, {
          itemCode: values.itemCode ?? "",
          itemName: values.itemName ?? "",
          sortOrder: values.sortOrder ?? 0,
          remark: values.remark ?? null,
        });
        message.success(t("dictionaryConfig.created"));
      }
      closeModal();
      void fetchList(activeType);
    } catch (e) {
      const err = e as Error & { status?: number; message?: string };
      if (err.status === 409) {
        message.error(t("dictionaryConfig.duplicateCode"));
      } else {
        message.error(
          t("dictionaryConfig.saveFailed") + ": " + (err.message ?? ""),
        );
      }
    }
  };

  const onToggleEnabled = async (rec: DictionaryItem, checked: boolean) => {
    try {
      await updateDictionaryItem(rec.id, { enabled: checked });
      message.success(t("dictionaryConfig.updated"));
      void fetchList(activeType);
    } catch (e) {
      // 启停切换只改 enabled，后端不会 409（编码不变）⇒ 无需 duplicateCode 分流
      const err = e as Error & { message?: string };
      message.error(
        t("dictionaryConfig.saveFailed") + ": " + (err.message ?? ""),
      );
    }
  };

  const onDelete = async (itemId: number) => {
    try {
      await deleteDictionaryItem(itemId);
      message.success(t("dictionaryConfig.deleted"));
      void fetchList(activeType);
    } catch (e) {
      const err = e as Error & { status?: number; message?: string };
      message.error(
        t("dictionaryConfig.saveFailed") + ": " + (err.message ?? ""),
      );
    }
  };

  const columns: ColumnsType<DictionaryItem> = [
    { title: t("dictionaryConfig.code"), dataIndex: "itemCode", key: "itemCode" },
    { title: t("dictionaryConfig.name"), dataIndex: "itemName", key: "itemName" },
    {
      title: t("dictionaryConfig.sortOrder"),
      dataIndex: "sortOrder",
      key: "sortOrder",
      width: 100,
    },
    {
      title: t("dictionaryConfig.enabled"),
      key: "enabled",
      width: 100,
      render: (_: unknown, rec: DictionaryItem) => (
        <Switch
          checked={rec.enabled}
          disabled={!isAdmin}
          onChange={(checked) => void onToggleEnabled(rec, checked)}
        />
      ),
    },
    { title: t("dictionaryConfig.remark"), dataIndex: "remark", key: "remark" },
  ];

  if (isAdmin) {
    columns.push({
      title: t("dictionaryConfig.actions"),
      key: "actions",
      width: 160,
      render: (_: unknown, rec: DictionaryItem) => (
        <Space>
          <Button size="small" onClick={() => onEdit(rec)}>
            {t("dictionaryConfig.edit")}
          </Button>
          <Popconfirm
            title={t("dictionaryConfig.deleteConfirm")}
            onConfirm={() => void onDelete(rec.id)}
          >
            <Button size="small" danger>
              {t("dictionaryConfig.delete")}
            </Button>
          </Popconfirm>
        </Space>
      ),
    });
  }

  return (
    <div>
      <PageHeader
        title={t("dictionaryConfig.title")}
        actions={
          <Space wrap>
            {isAdmin ? (
              <Button type="primary" onClick={onCreate}>
                {t("dictionaryConfig.add")}
              </Button>
            ) : null}
            <Button onClick={() => void fetchList(activeType)}>
              {t("dictionaryConfig.refresh")}
            </Button>
            {!isAdmin ? (
              <span style={{ color: "rgba(0,0,0,0.45)" }}>
                {t("dictionaryConfig.adminOnly")}
              </span>
            ) : null}
          </Space>
        }
      />
      <Tabs
        activeKey={activeType}
        onChange={setActiveType}
        items={DICT_TYPES.map((dictType) => ({
          key: dictType,
          label: dictType,
        }))}
      />
      <Table
        rowKey="id"
        columns={columns}
        dataSource={items}
        loading={loading}
        pagination={pagination}
      />
      <Modal
        open={modalOpen}
        title={editing ? t("dictionaryConfig.editTitle") : t("dictionaryConfig.createTitle")}
        onOk={() => void form.submit()}
        onCancel={closeModal}
        destroyOnHidden
        afterOpenChange={(open) => {
          // 弹窗完全打开、Form 子组件已挂载后再写值，避免 destroyOnHidden
          // 重挂载时序丢回填（同 OntologyPropertyAdminPage / ClassTab 的处理）
          if (open && pendingFormValues.current) {
            void form.setFieldsValue(pendingFormValues.current);
            pendingFormValues.current = null;
          }
        }}
      >
        <Form form={form} layout="vertical" onFinish={onSubmit}>
          <Form.Item
            name="itemCode"
            label={t("dictionaryConfig.code")}
            rules={[
              { required: true, message: t("dictionaryConfig.codeRequired") },
            ]}
          >
            <Input disabled={editing !== null} />
          </Form.Item>
          <Form.Item
            name="itemName"
            label={t("dictionaryConfig.name")}
            rules={[
              { required: true, message: t("dictionaryConfig.nameRequired") },
            ]}
          >
            <Input />
          </Form.Item>
          <Form.Item name="sortOrder" label={t("dictionaryConfig.sortOrder")}>
            <InputNumber min={0} style={{ width: "100%" }} />
          </Form.Item>
          <Form.Item name="remark" label={t("dictionaryConfig.remark")}>
            <TextArea rows={2} />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
