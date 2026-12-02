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
import { useCallback, useEffect, useState } from "react";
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

  const fetchList = useCallback(
    async (dictType: string) => {
      setLoading(true);
      try {
        setItems(await listDictionaryItems(dictType));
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
    setEditing(null);
    form.resetFields();
    setModalOpen(true);
  };

  const onEdit = (rec: DictionaryItem) => {
    setEditing(rec);
    form.setFieldsValue(rec);
    setModalOpen(true);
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
      setModalOpen(false);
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
    <div style={{ padding: 24 }}>
      <Tabs
        activeKey={activeType}
        onChange={setActiveType}
        items={DICT_TYPES.map((dictType) => ({
          key: dictType,
          label: dictType,
        }))}
      />
      <Space style={{ marginBottom: 16 }}>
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
        onCancel={() => setModalOpen(false)}
        destroyOnClose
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
