/** 数据源新增/编辑表单的类型与默认值（与 DatasourcePage 共用）。 */
import type { DataSourceType } from "../../types/datasource";

export interface FormValues {
  name: string;
  type: DataSourceType;
  host: string;
  port: number;
  databaseName: string;
  username: string;
  password?: string;
  description?: string;
  isActive: boolean;
  isDefault: boolean;
  oracleVersion: string | null;
  // 空数组 = 全员可见（提交层转 null）
  visibleRoles: string[];
}

export const EMPTY_FORM: FormValues = {
  name: "",
  type: "postgresql",
  host: "",
  port: 5432,
  databaseName: "",
  username: "",
  password: "",
  description: "",
  isActive: true,
  isDefault: false,
  oracleVersion: null,
  visibleRoles: [],
};

/** 连接测试所需的表单字段。 */
export const CONN_FIELDS = [
  "type",
  "host",
  "port",
  "databaseName",
  "username",
  "password",
] as const;
