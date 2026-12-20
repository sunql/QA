/** Object actions / rules / functions sandbox types (ONT-05 · V1.4). */

export type ActionKind = "RULE" | "FUNCTION" | "ACTION";

export interface ActionParamsSchema {
  allowedFields?: string[];
  required?: string[];
  types?: Record<string, string>;
  maxLength?: Record<string, number>;
  defaults?: Record<string, unknown>;
  units?: Record<string, string[]>;
}

export interface ActionCapability {
  id: number;
  kind: ActionKind;
  name: string;
  version: number;
  handlerRef: string;
  description?: string | null;
  paramsSchema: ActionParamsSchema;
  status: "ENABLED" | "DISABLED";
  disabledReason?: string | null;
  available: boolean;
  createdBy?: string | null;
  createdTime: string;
  updatedTime?: string | null;
}

export interface ActionBinding {
  id: number;
  objectCode: string;
  kind: ActionKind;
  capabilityName: string;
  capabilityId: number;
  capabilityVersion: number;
  capabilityStatus: "ENABLED" | "DISABLED";
  disabledReason?: string | null;
  allowedRoles: string[];
  enabled: boolean;
  effectiveAvailable: boolean;
  revision: number;
  updatedBy?: string | null;
  updatedTime: string;
}

export interface CapabilitiesView {
  capabilities: ActionCapability[];
  bindings: ActionBinding[];
}

export interface BindingUpsertPayload {
  objectCode: string;
  kind: ActionKind;
  capabilityName: string;
  capabilityVersion: number;
  allowedRoles: string[];
  enabled: boolean;
  expectedRevision: number;
}
