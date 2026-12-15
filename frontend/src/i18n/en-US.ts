export const enUS = {
  userMenu: {
  profile: "Profile",
  changePassword: "Change Password",
  logout: "Sign Out",
  changePasswordHint: "Please change your password on first login",
  displayName: "{displayName} ({username})"
},
  auth: {
  login: {
    title: "Sign in to {brand}",
    username: "Username",
    password: "Password",
    rememberMe: "Remember me",
    submit: "Sign in",
    forgot: "Forgot password? Contact your admin",
    invalidCredentials: "Invalid username or password",
    accountDisabled: "Account disabled, contact your admin",
    rateLimited: "Too many attempts, please try later",
    networkError: "Network error, please try again",
    tagline: "Enterprise Intelligence Platform · AI Assistants",
    footer: "Enterprise Intelligence Platform"
  },
  changePassword: {
    title: "Change Password",
    oldPassword: "Current Password",
    newPassword: "New Password",
    confirmPassword: "Confirm New Password",
    policyHint: "≥8 chars with letters and digits",
    weak: "Password must be ≥8 chars with letters and digits",
    mismatch: "Passwords do not match",
    oldWrong: "Current password is incorrect",
    success: "Password changed, please sign in again"
  },
  profile: {
    title: "Profile",
    username: "Username",
    displayName: "Display Name",
    email: "Email",
    roles: "Roles",
    organizations: "Organizations",
    lastLogin: "Last Login",
    tenant: "Tenant",
    editPassword: "Change Password"
  }
},
  common: {
  refresh: "Refresh",
  retry: "Retry",
  edit: "Edit",
  delete: "Delete",
  save: "Save",
  actions: "Actions",
  more: "More",
  version: "Version",
  close: "Close",
  cancel: "Cancel",
  confirm: "Confirm",
  send: "Send",
  copy: "Copy",
  copied: "Copied",
  reset: "Reset",
  enabled: "Enabled",
  disabled: "Disabled",
  active: "Active",
  none: "(None)",
  dash: "-",
  totalItems: "{total} total",
  emDash: "—",
  next: "Next",
  prev: "Previous",
  parse: "Parse",
  reasoning: "Reasoning",
  rationale: "Rationale",
  aiAssistApply: "Apply Suggestions",
  suggestedThresholds: "Suggested Thresholds"
},
  appLayout: {
  // 品牌名是运行时参数（system_config），不在 i18n 字典里 —— 见 src/branding/defaults.ts。
  menu: {
    models: "Model Config",
    embeddings: "Embedding",
    chat: "AIChatService",
    ontology: "Ontology",
    datasource: "Data Sources",
    dataQuality: "Data Quality",
    dataQualityGenerate: "Rule Generation Wizard",
    dataQualityReport: "Evaluation Reports",
    lineage: "Data Lineage",
    entityMapping: "Code Mapping",
    kpiCatalog: "KPI Catalog",
    kpiGovernance: "KPI Governance",
    features: "Feature Catalog",
    usage: "Usage Dashboard",
    status: "Service Status",
    graph: "Neo4j Graph DB",
    vectors: "Milvus Vector DB",
    supplier360: "Supplier 360°",
    supplierRisk: "Supplier Risk",
    agentRuntime: "Agent Runtime",
    agentOrchestration: "Orchestration Profiles",
    agentTasks: "Agent Tasks",
    agents: "Agent Registry",
    businessObjects: "Business Objects",
    objectWorkbench: "Object Workbench",
    documents: "Document Center",
    adminAudit: "Audit Logs",
    semanticRelease: "Semantic Releases",
    discoveryReview: "Discovery Review",
    ontologyProperties: "Ontology Property Management"
  },
  themeToggle: "Toggle dark mode",
  themeDark: "Dark",
  themeLight: "Light",
  languageSwitch: "Switch Language",
  menuLoadFailed: "Menu failed to load",
  menuEmpty: "No authorized menus",
  openMenu: "Open menu",
  collapseSidebar: "Collapse sidebar",
  expandSidebar: "Expand sidebar",
  primaryNav: "Primary navigation",
  secondaryNav: "Secondary navigation",
  breadcrumb: "Breadcrumb",
  homeShortcut: "Home shortcut",
},
  menu: {
  section: {
    aiAgent: "AI Agent",
    analytics: "Smart Analytics",
    enterpriseWiki: "Enterprise Wiki",
    bizConfig: "Business Config",
    foundation: "Foundation",
    systemConfig: "System Config",
    auditSecurity: "Audit & Security",
    research: "Research",
    procurement: "Procurement",
  },
  item: {
    home: "Home",
    chat: "AIChatService",
    agentRuntime: "Agent Runtime",
    agentOrchestration: "Orchestration Profiles",
    agentTasks: "Agent Tasks",
    agents: "Agent Registry",
    supplier360: "Supplier 360°",
    supplierRisk: "Supplier Risk",
    reports: "Reports",
    ontology: "Ontology",
    dataQuality: "Data Quality",
    dataQualityGenerate: "Rule Generation Wizard",
    dataQualityReport: "Evaluation Reports",
    lineage: "Data Lineage",
    entityMapping: "Code Mapping",
    kpiCatalog: "KPI Catalog",
    kpiGovernance: "KPI Governance",
    features: "Feature Catalog",
    businessObjects: "Business Objects",
    dataDomains: "Data Domains",
    semanticRelease: "Semantic Releases",
    ontologyProperties: "Ontology Property Management",
    datasource: "Data Sources",
    localImport: "Local Data Initialization",
    documents: "Document Center",
    dictionaryConfig: "Dictionaries",
    opsDashboard: "Operations Dashboard",
    retrievalEval: "Retrieval Eval",
    usage: "Usage Dashboard",
    graph: "Neo4j Graph DB",
    vectors: "Milvus Vector DB",
    models: "Model Config",
    embeddings: "Embedding",
    status: "Service Status",
    adminAudit: "Audit Logs",
    adminFeatureRules: "Feature Rules",
    adminUsers: "Users",
    adminRoles: "Roles",
    adminOrganizations: "Organizations",
    adminMenus: "Menus",
    adminSystemConfig: "System Config",
    adminTools: "Tool Management",
    wikiPages: "Knowledge Pages",
    wikiImport: "Knowledge Import",
    wikiConflicts: "Conflict Detection",
    wikiSuggestions: "Structure Suggestions",
    wikiCoverage: "Coverage Dashboard",
    wikiGraph: "Knowledge Graph",
    wikiChat: "Wiki Chat",
    wikiLinks: "Wiki Link Management",
    wikiCategories: "Wiki Category Management",
    dataQualityRuleParams: "Data Quality / Rule Config (Structured)",
    profile: "Profile",
    changePassword: "Change Password",
    researchSession: "Research Session",
    researchCompare: "Research Compare",
    procurementRfq: "RFQ Drafts",
    procurementBindings: "Source Bindings",
    procurementKnowledge: "Procurement Knowledge",
    procurementAgents: "Agent Scenarios",
    procurementCopilot: "Procurement Copilot",
    procurementPendingDelivery: "Pending delivery lines",
    procurementChase: "Chase Orders",
    workflowInstances: "Workflow Instances",
    workflowApprovals: "My Approvals",
    workflowDefinitions: "Workflow Definitions",
    contractClauses: "Contract Clause Review",
    documentRelationReview: "Document Relation Review"
  }
},
  retrievalEval: {
    title: "Retrieval Eval",
    compareHint: "Select exactly two runs to compare",
    compare: "Compare",
    compareTitle: "Retrieval Eval Comparison",
    detailTitle: "Run Detail",
    viewDetail: "View Details",
    runAt: "Run At",
    goldenVersion: "Golden Version",
    gitSha: "Git SHA",
    caseCount: "Cases",
    corpusDocCount: "Corpus Docs",
    duration: "Duration",
    status: "Result",
    actions: "Actions",
    passed: "Passed",
    failed: "Failed",
    metric: "Metric",
    actual: "Actual",
    threshold: "Threshold",
    metricPassed: "Pass",
    metricsDetail: "Metric Details",
    failedCases: "Failed Cases",
    noFailures: "No failures",
    caseType: "Type",
    question: "Question",
    baselineA: "Baseline (a)",
    newerB: "Newer (b)",
    delta: "Delta (b − a)",
    empty: "No eval runs yet",
    loadFailed: "Failed to load eval runs",
    compareFailed: "Failed to compare eval runs",
    metricNames: {
      hitAt3: "Hit@3",
      hitAt5: "Hit@5",
      mrr: "MRR",
      pageHitRate: "Page Hit Rate",
      negativeRejectRate: "Negative Reject Rate"
    }
  },
  opsDashboard: {
    title: "Operations Dashboard",
    windowLabel: "Window",
    window24h: "24 hours",
    window72h: "72 hours",
    window7d: "7 days",
    window30d: "30 days",
    lastUpdated: "Data time: {time}",
    forbidden: "Administrator permission required",
    loadFailed: "Failed to load operations data",
    empty: "No processing tasks in this window",
    noRecall: "No retrieval eval snapshot yet",
    severitySections: {
      queue: "Queue",
      failure: "Failures",
      recall: "Recall"
    },
    severityLevels: {
      ok: "OK",
      warn: "Warning",
      error: "Error",
      unknown: "Unknown"
    },
    sections: {
      queue: "Queue",
      timing: "Stage Timing",
      failure: "Failures",
      review: "Review",
      evidence: "Available Evidence",
      recall: "Effective Recall"
    },
    queue: {
      active: "Active Jobs",
      queued: "Queued",
      leased: "Leased",
      running: "Running",
      oldestWait: "Oldest Wait",
      stage: "Stage",
      kind: "Kind"
    },
    timing: {
      metric: "Metric",
      queueWait: "Queue Wait",
      parse: "Parse",
      index: "Index",
      jobTotal: "Job Execution",
      endToEnd: "End to End",
      samples: "Samples",
      avg: "Avg",
      p50: "P50",
      p95: "P95",
      max: "Max"
    },
    failure: {
      byStage: "Failure Rate by Stage",
      byErrorCode: "Error Code Breakdown",
      stage: "Stage",
      kind: "Kind",
      succeeded: "Succeeded",
      failed: "Failed",
      total: "Total",
      failureRate: "Failure Rate",
      errorCode: "Error Code",
      count: "Count",
      runLevelParse: "Parse Run Diagnostics",
      runLevelIndex: "Index Run Diagnostics"
    },
    review: {
      item: "Item",
      blocks: "Parse Blocks",
      clauseCandidates: "Clause Candidates",
      graphicRelations: "Graphic Relations",
      graphicEvidence: "Graphic Evidence",
      workbookIssues: "Workbook Issues",
      reviewed: "Reviewed",
      total: "Total",
      rate: "Review Rate",
      acceptanceRate: "Acceptance Rate"
    },
    evidence: {
      documents: "Documents",
      clauses: "Clauses",
      applicable: "Applicable Docs",
      withAccepted: "With Accepted",
      aiReady: "AI Ready",
      accepted: "Accepted",
      reviewed: "Reviewed",
      rate: "Coverage Rate"
    },
    recall: {
      hitAt3: "Hit@3",
      hitAt5: "Hit@5",
      mrr: "MRR",
      pageHitRate: "Page Hit Rate",
      negativeRejectRate: "Negative Reject Rate",
      sampleCount: "Sample Count",
      runAt: "Eval Time",
      engine: "Engine",
      caseCount: "Cases",
      fresh: "Fresh",
      stale: "Stale",
      passed: "Passed",
      notPassed: "Not Passed",
      viewEval: "View Eval Details"
    },
    notes: {
      title: "Data Gaps",
      LEGACY_QUEUE_WAIT_MISSING: "Some historical tasks lack a start timestamp; queue-wait samples are incomplete ({count})",
      NO_PUBLISHED_PARSE_RUN: "No published parse run in this window ({count})",
      CONTRACT_DOCS_WITHOUT_CANDIDATES: "Contract documents without clause candidates ({count})",
      NO_RECALL_RUN: "No retrieval eval snapshot yet ({count})",
      RECALL_SNAPSHOT_STALE: "Retrieval eval snapshot is stale ({count})"
    }
  },
  rbac: {
  common: {
    create: "Create",
    edit: "Edit",
    delete: "Delete",
    refresh: "Refresh",
    save: "Save",
    cancel: "Cancel",
    actions: "Actions",
    confirmDelete: "Delete",
    grant: "Grant",
    view: "View",
    enabled: "Enabled",
    disabled: "Disabled",
    selectPlaceholder: "Select",
    none: "(none)"
  },
  errors: {
    failed: "Operation failed",
    loadFailed: "Failed to load",
    partialCreated: "User created, but role/organization assignment failed. Edit the user to set them"
  },
  messages: {
    created: "Created",
    updated: "Updated",
    deleted: "Deleted",
    granted: "Permissions saved"
  },
  menu: {
    noMenus: "No grantable menus"
  },
  user: {
    title: "Users",
    username: "Username",
    displayName: "Display Name",
    email: "Email",
    enabled: "Enabled",
    roles: "Roles",
    organizations: "Organizations",
    create: "New User",
    edit: "Edit User",
    selectRoles: "Assign roles",
    selectOrgs: "Assign organizations",
    grantMenu: "Grant menus",
    effectiveTitle: "Effective permissions",
    superuserHint: "This user holds the admin role and can access every menu (menu grants do not constrain it).",
    effectiveMenu: "Effective menus (union of all sources)",
    directGrant: "Direct grants (user)",
    roleGrant: "Via roles",
    orgGrant: "Via organizations",
    password: "Password",
    passwordPlaceholder: "Leave blank to keep current password",
    passwordStrengthHint: "Min 8 chars, must contain letter and digit",
    passwordTooLong: "Password UTF-8 bytes exceed 72"
  },
  role: {
    code: "Role Code",
    name: "Role Name",
    description: "Description",
    builtin: "Built-in",
    isBuiltin: "Built-in admin",
    notBuiltin: "Custom",
    create: "New Role",
    edit: "Edit Role",
    grantMenu: "Grant menus",
    viewPerm: "View permissions"
  },
  organization: {
    code: "Org Code",
    name: "Org Name",
    parent: "Parent Org",
    sortOrder: "Sibling order",
    description: "Description",
    create: "New Organization",
    edit: "Edit Organization",
    grantMenu: "Grant menus",
    viewPerm: "View permissions",
    treeView: "Tree view",
    listView: "List view",
    selectParent: "Select parent (empty = root)",
    rootOrg: "(Root)",
    dragHint: "Drag a node to change its parent",
    cycleError: "Cannot move an org into its own descendant (would create a cycle)",
    empty: "No organizations yet",
    moved: "Parent updated",
    moveFailed: "Update failed"
  },
  menuPage: {
    code: "Code",
    label: "Label",
    labelKey: "Label key",
    labelKeyHint: "i18n key (e.g. menu.item.xxx) or plain text (missing key falls back to the text)",
    icon: "Icon",
    parent: "Section",
    path: "Route path",
    sortOrder: "Sort",
    visible: "Visible",
    hasChildren: "Has children",
    nodeType: "Node type",
    section: "Section",
    item: "Menu item",
    create: "New Menu",
    edit: "Edit Menu",
    pathRequired: "Menu item requires a path",
    parentRequired: "Menu item requires a parent section",
    permissionCode: "Permission code (reserved)",
    treeView: "Tree view",
    listView: "List view",
    moveSameLevelHint: "Same-level drag is disabled; edit parentCode in the modal",
    cycleError: "Cannot move a node into its own descendant (would create a cycle)",
    sectionNoNest: "A section cannot be nested under another section",
    moved: "Parent updated",
    moveFailed: "Update failed",
    empty: "No menu items"
  }
},
  semanticSearchButton: "Semantic Search",
  errors: {
  requestFailed: "Request failed",
  requestFailedHttp: "Request failed (HTTP {status})",
  networkError: "Network error, please try again later",
  unknownError: "Unknown error",
  noStreamSupport: "Current browser does not support streaming responses"
},
  pages: {
  chat: "AIChatService",
  ontology: "Ontology Management",
  datasource: "Data Source Management",
  dataQuality: "Data Quality Management",
  entityMapping: "Cross-System Code Mapping",
  modelConfig: "Model Configuration",
  embeddings: "Embedding Services",
  usage: "Usage Dashboard",
  status: "Service Status",
  searchEmpty: "No ontology items matched. Ensure you have synced embeddings via the edit form or /embeddings/sync."
},
  toast: {
  created: "Created successfully",
  updated: "Updated successfully",
  deleted: "Deleted",
  enabled: "Enabled",
  disabled: "Disabled",
  connectSuccess: "Connection successful: {message}",
  connectFailed: "Connection failed: {message}",
  networkError: "Network error",
  pleaseSelectDatasource: "Please select a data source first",
  pleaseFillPassword: "Please fill in the password before testing connection",
  sqlCopied: "SQL copied",
  copyFailed: "Copy failed: {message}",
  versionUpdated: "Updated (new version created)",
  previewFailed: "Failed to generate import preview",
  importFailed: "Import failed, see error details",
  schemaLoadFailed: "Failed to load schema. Check the datasource and retry",
  schemaCached: "Schema cached ({count} tables)"
},
  queryPlan: {
  panelLabel: "View Query Plan",
  interpretation: "Interpretation",
  target: "Query Target",
  tables: "Involved Tables",
  selectedFields: "Selected Fields",
  aggregation: "Aggregation",
  groupBy: "Group By",
  filters: "Filters",
  sort: "Sort",
  joins: "JOIN Relationships",
  rowLimit: "Row Limit",
  viewSql: "View SQL",
  dataQuality: {
    unevaluated: "DQ: Not evaluated",
    tooltip: {
      unevaluated: "This table has no DQ evaluation. Visit Data Quality page to trigger.",
      view: "Click for details"
    }
  }
},
  multiStep: {
  summaryTotal: "{total} steps",
  summarySuccess: "{success} succeeded",
  summaryFailed: "{failed} failed",
  summaryRunning: "Running ({current}/{total})",
  summaryPending: "{total} steps · pending",
  elapsed: "{seconds}s",
  statusPending: "Pending",
  statusRunning: "Running",
  statusDone: "Done",
  statusCompressed: "Compressed",
  statusError: "Failed",
  summaryStep: "Summary",
  resume: "Resume",
  resumeChooseModel: "Choose resume model",
  resumeSameModelHint: "(This model just failed; retry or pick another)",
  resumeWithSelected: "Resume with selected",
  resumeWithOriginal: "Resume with original",
  resumeFailed: "Resume failed: {message} (the previous answer was kept; you can resume again)",
  compressedRows: "Data compressed ({from} → {to} rows)",
  KPI_DATASOURCE_MISMATCH: "The KPI's bound datasource does not match your currently selected datasource"
},
  agentTrace: {
  panelLabel: "View execution trace",
  summary: "{steps} steps · {iterations} rounds · {duration}",
  statusAnswered: "Completed",
  statusMaxIterations: "Iteration limit reached",
  iterationLabel: "Round {n}",
  stepFailed: "Failed",
  truncated: "Trace too long; showing the first 50 steps"
},
  messageItem: {
  cost: "Cost: ${amount}",
  model: "Model: {name}",
  typing: "Typing…",
  validationDetail: "Validation details",
  affinityLocked: "🔒 Locked to {model} · {turns} turns remaining",
  classRecallTruncated: "This query hit the recall window limit ({total} tables); some related tables may be excluded. Try a more specific question or ask an admin to adjust the recall window.",
  classRecallFallback: "Table recall is temporarily unavailable; tables were picked by warehouse layer order (bounded by the recall window limit), which may affect answer accuracy.",
  classRecallRescue: "Table recall degraded: {total} tables were selected by keyword anchoring (vector search returned no usable table); answer accuracy may be affected.",
  classRecallDatasourceFiltered: "Filtered {total} cross-source tables for the current datasource.",
  classRecallDatasourceSkipped: "No datasource selected or datasource catalog missing; cross-source filtering was not applied this turn.",
  classRecallAnchored: "Anchored {total} tables by keywords.",
  interrupted: "This answer was interrupted: the content generated before the connection dropped is incomplete. Please ask again for a complete answer.",
  errorHints: {
    permission: "Your account is not allowed to perform this action. Ask an administrator for access and retry.",
    providerTransient: "The model service is temporarily unavailable. Please retry later.",
    providerProtocol: "The model returned an unparseable result. Try rephrasing your question.",
    queryTimeout: "The query timed out. Narrow the time range or reduce dimensions and retry.",
    dbConnectivity: "The data source is unreachable. Verify the database is available and retry.",
    sqlSyntax: "The generated SQL failed the safety check. Rephrase your question and retry.",
    schemaReference: "A referenced table or column was not recognized. Check the terms or add the business object and retry."
  }
},
  suggestedAgent: {
  title: "Suggested Agent",
  confidence: "Confidence: {percent}",
  hint: "Type \"use SUPPLIER_XXX_AGENT …\" to run this agent"
},
  supplier360: {
  cardTitle: "Supplier 360° View",
  fetchedAt: "Fetched at: {time}",
  field: {
    enterpriseKey: "Enterprise Key",
    owner: "Owner",
    matchRule: "Match Rule",
    effective: "Effective Period"
  },
  section: {
    entityCodes: "Cross-System Codes",
    kpis: "Key Metrics (Feature)"
  },
  empty: {
    entityCodes: "No cross-system code registered for this supplier",
    kpis: "No enabled feature definition"
  },
  kpi: {
    name: "Metric",
    value: "Current Value",
    window: "Window",
    validAt: "Valid At",
    placeholder: "No data"
  }
},
  reportsPage: {
  title: "My Reports",
  hint: "Pick a template, fill in its parameters and generate a report synchronously. New reports enter PENDING_REVIEW and become visible to everyone once approved (APPROVED).",
  templates: {
    loadFailed: "Failed to load report templates"
  },
  generate: {
    template: "Template",
    submit: "Generate",
    success: "Report #{id} generated, pending review",
    failed: "Failed to generate report",
    missingParams: "Please fill required parameters: {fields}"
  },
  list: {
    colId: "ID",
    colTitle: "Title",
    colStatus: "Status",
    colCreatedBy: "Created By",
    colCreatedTime: "Created Time",
    colActions: "Actions",
    view: "View",
    review: "Review",
    total: "{n} items",
    loadFailed: "Failed to load report list"
  },
  detail: {
    title: "Report Detail",
    summary: "Summary",
    meta: "Template {template} · by {creator} · {time}",
    reviewNote: "Review note ({by}): {note}",
    loadFailed: "Failed to load report detail"
  },
  section: {
    empty: "No data",
    notFound: "(metric not found in catalog)",
    renderError: "Data binding failed for this section"
  },
  review: {
    title: "Review Report #{id}",
    approve: "Approve",
    reject: "Reject",
    submit: "Submit",
    notePlaceholder: "Review note (optional)",
    success: "Review submitted",
    failed: "Review failed"
  },
  status: {
    pending: "Pending Review",
    approved: "Approved",
    rejected: "Rejected"
  }
},
  supplier360Page: {
  title: "Supplier 360° Direct Query",
  hint: "Enter enterprise_key (5-9 digit BIGINT) to load master data + cross-system codes + key features. Or ask AIChatService 'show 360° view of supplier X'.",
  placeholder: "Enter enterprise_key",
  query: "Query",
  invalidKey: "Please enter a valid enterprise_key (5-9 digits)",
  notFound: "Supplier enterprise_key={key} does not exist or is not registered in entity_mapping",
  requestFailed: "Query failed: {message}"
},
  supplierRisk: {
  cardTitle: "Supplier Risk Assessment",
  fetchedAt: "Assessed at: {time}",
  levelSource: "Path: {source}",
  riskPointsLabel: "Key Risk Points",
  sourceLlm: "LLM generated",
  sourceFallback: "Template fallback",
  cost: "Cost: {amount}",
  empty: {
    riskPoints: "No risk points available"
  },
  section: {
    actions: "Recommended Actions",
    contributions: "Feature Contributions"
  },
  contribution: {
    feature: "Feature",
    value: "Value",
    threshold: "Threshold",
    passed: "Status",
    passedOk: "Pass",
    passedFail: "Fail",
    note: "Note",
    placeholder: "No data"
  }
},
  supplierRiskPage: {
  title: "Supplier Risk Agent Direct Query",
  hint: "Enter enterprise_key (5-9 digit BIGINT) to assess risk level + key risk points + recommended actions. Or ask AIChatService 'risk of supplier X'.",
  placeholder: "Enter enterprise_key",
  query: "Query",
  invalidKey: "Please enter a valid enterprise_key (5-9 digits)",
  notFound: "Supplier enterprise_key={key} does not exist or is not registered in entity_mapping",
  requestFailed: "Query failed: {message}"
},
  graphTraversal: {
  cardTitle: "Knowledge Graph Reasoning",
  maxHops: "Traverse {hops} hops",
  fetchedAt: "Executed: {time}",
  reachable: "Reachable entity types:",
  table: {
    depth: "Hop",
    relation: "Relation",
    from: "Prev Hop",
    to: "To"
  },
  empty: {
    hops: "No related business entities within {maxHops} hops",
    types: "None"
  }
},
  graphTraversalPage: {
  title: "Business Knowledge Graph · Multi-hop Traversal",
  hint: "Start from a business entity (Supplier / Material / Purchase Order / Goods Receipt / Incoming Inspection / NCR / Contract) and reason across hops to see reachable entities on the supply-chain path. Or ask AIChatService 'what materials does supplier X involve'.",
  startType: "Start type",
  startKey: "Entity key (enterprise_key / document_id)",
  startKeyPlaceholder: "e.g. 10105",
  maxHops: "Max hops",
  query: "Traverse",
  invalidKey: "Please enter an entity key",
  requestFailed: "Traversal failed: {message}",
  empty: "No data"
},
  agentOptions: {
  title: "Agent Options",
  fetchFailed: "Failed to fetch agent vocabulary: {message}"
},
  agentRuntime: {
  owner: "Owner: {owner}",
  executedAt: "Executed: {time}",
  rawDetail: "Raw tool result",
  cost: "Cost: ${amount}"
},
  agentRuntimePage: {
  title: "Agent Runtime · Direct Invocation",
  hint: "Pick an Agent with a tool bound (only runnable=true shown) and enter natural language (with supplier enterprise_code or name) to trigger its tool directly. Or mention the Agent by name in AIChatService (e.g. 'use supplier_risk_agent to assess supplier 10105'). Metadata-only Agents (no tool bound, e.g. SUPPLIER_OTD_REPORT) are listed in Agent Registry — see description for phase scheduling.",
  selectPlaceholder: "Select Agent",
  inputPlaceholder: "e.g. assess the risk of supplier 10105",
  run: "Run",
  loadFailed: "Failed to load Agent list",
  selectAgent: "Please select an Agent first",
  emptyInput: "Please enter an instruction",
  error404: "Agent {code} is not registered",
  error409: "Agent {code} is not runnable (status != ACTIVE or no tool bound)",
  error403: "Agent {code} lacks a read policy for its data object (deny-by-default)",
  error422: "Could not parse execution args from input (provide a supplier enterprise_code, e.g. 'supplier 10105')",
  requestFailed: "Run failed: {message}"
},
  agentOrchestration: {
  title: "Agent Orchestration Profiles",
  subtitle: "Configure orchestration instructions, bindable read-only tools and default budget limits for an Agent. A new profile is created disabled and only takes effect after an explicit toggle.",
  createButton: "New Profile",
  editButton: "Edit",
  cancelButton: "Cancel",
  refreshButton: "Refresh",
  createTitle: "New Orchestration Profile",
  editTitle: "Edit Orchestration Profile",
  createSubmit: "Create",
  editSubmit: "Save",
  columns: {
    agentCode: "Agent Code",
    tools: "Bound Tools",
    enabled: "Enabled",
    revision: "Revision",
    actions: "Actions"
  },
  status: {
    enabled: "Enabled",
    disabled: "Disabled"
  },
  form: {
    agentCode: "Agent Code",
    agentCodePlaceholder: "Select an Agent",
    instructions: "Orchestration Instructions",
    instructionsPlaceholder: "Describe the orchestration strategy and constraints of this Agent",
    toolNames: "Bound Tools",
    toolNamesPlaceholder: "Select the read-only tools this Agent may call",
    defaultMaxIterations: "Default Max Iterations",
    defaultMaxToolCalls: "Default Max Tool Calls",
    defaultMaxCostUsd: "Default Max Cost (USD)",
    defaultTimeoutSeconds: "Default Timeout (seconds)",
    maxObservationChars: "Max Observation Chars"
  },
  messages: {
    created: "Orchestration profile created, currently disabled",
    updated: "Orchestration profile updated",
    toggled: "Enabled state updated",
    loadAgentsFailed: "Failed to load the Agent list",
    loadToolsFailed: "Failed to load the available tool list",
    loadProfilesFailed: "Failed to load the orchestration profile list",
    createFailed: "Failed to create the orchestration profile",
    updateFailed: "Failed to update the orchestration profile",
    toggleFailed: "Failed to toggle the enabled state",
    conflict: "The profile was changed by someone else, please refresh and retry",
    duplicate: "This Agent already has an orchestration profile",
    forbidden: "You are not allowed to modify this Agent's orchestration profile",
    agentNotFound: "The Agent or orchestration profile was not found",
    validationFailed: "Validation failed: {detail}",
    validationFailedGeneric: "Validation failed, please check the input values",
    agentRequired: "Please select an Agent",
    instructionsRequired: "Please enter the orchestration instructions"
  },
  empty: {
    profiles: "No orchestration profiles",
    tools: "No read-only tools available"
  },
  toolCount: "{count} tools bound"
},
  agentTask: {
  title: "Agent Tasks",
  subtitle: "Create an Agent orchestration run and watch its trajectory step by step; resume a paused run with supplementary input or an extra budget.",
  form: {
    profileLabel: "Orchestration Profile",
    profilePlaceholder: "Select an enabled orchestration profile",
    modelLabel: "Model",
    modelPlaceholder: "Select an active model",
    inputLabel: "Task Input",
    inputPlaceholder: "Describe the task the Agent should execute",
    createButton: "Create Run"
  },
  run: {
    id: "Run ID: {runId}",
    status: "Run Status",
    pauseReason: "Pause Reason",
    cancelButton: "Cancel Run",
    cancelRequested: "Cancellation requested; the run is still going, waiting for the next poll to confirm.",
    runError: "Run failed: {message}",
    runErrorCode: "Error code: {code}",
    resumeTitle: "Resume Run",
    resumeButton: "Resume Run",
    supplementaryInputLabel: "Supplementary Input",
    supplementaryInputPlaceholder: "Answer the Agent's question to continue",
    budgetTitle: "The budget is exhausted, add the matching budget to resume.",
    increment: {
      iteration: "Additional Iterations",
      tool: "Additional Tool Calls",
      cost: "Additional Cost Limit (USD)",
      time: "Additional Timeout (seconds)"
    }
  },
  status: {
    QUEUED: "Queued",
    RUNNING: "Running",
    PAUSED: "Paused",
    SUCCEEDED: "Succeeded",
    FAILED: "Failed",
    CANCELLED: "Cancelled"
  },
  pause: {
    NEEDS_INPUT: "Supplementary input required",
    AMBIGUOUS: "Ambiguous, needs clarification",
    PERMISSION_DENIED: "Tool permission denied",
    BUDGET_EXHAUSTED: "Budget exhausted",
    TOOL_FAILED: "Tool execution failed",
    PLANNER_OUTPUT_INVALID: "Planner output is invalid",
    AGENT_UNAVAILABLE: "Agent unavailable",
    INFRASTRUCTURE_ERROR: "Infrastructure error"
  },
  messages: {
    loadProfilesFailed: "Failed to load the orchestration profile list",
    loadModelsFailed: "Failed to load the model list",
    profileRequired: "Please select an enabled orchestration profile",
    modelRequired: "Please select a model",
    inputRequired: "Please enter the task content",
    createFailed: "Failed to create the run",
    resumeFailed: "Failed to resume the run",
    cancelFailed: "Failed to cancel the run",
    resumeInputRequired: "Please fill in the supplementary input first",
    resumeIncrementRequired: "Please fill in the budget increment first",
    budgetDetailMissing: "The backend returned no budget detail, so no budget increment can be matched",
    runNotFound: "The run was not found; it may have been deleted or is not accessible to you",
    conflict: "The tool bindings changed and caused a conflict, please create the run again",
    forbidden: "You are not allowed to operate on this run",
    validationFailed: "The request was rejected: {detail}",
    validationFailedGeneric: "The request parameters failed validation",
    networkError: "Network error, please try again later",
    requestFailed: "Operation failed: {message}"
  },
  empty: {
    steps: "No trajectory yet"
  },
  timeline: {
    planLabel: "Plan",
    toolLabel: "Tool Call",
    stepNo: "Step {no}",
    iterationNo: "Iteration {no}",
    status: {
      RUNNING: "Running",
      SUCCEEDED: "Succeeded",
      FAILED: "Failed",
      SKIPPED: "Skipped"
    },
    action: {
      CALL_TOOL: "Call Tool",
      ASK_USER: "Ask User",
      FINISH: "Final Answer"
    },
    planSummary: "Plan Summary",
    toolName: "Tool Name",
    toolArgs: "Arguments",
    observation: "Observation",
    showOutput: "Show Output",
    hideOutput: "Hide Output",
    truncated: "Output truncated (original length {chars} chars)",
    stepError: "Step failed: {message}",
    question: "Agent Question",
    planAnswer: "Plan Answer",
    finalAnswer: "Final Answer",
    cost: {
      MEASURED: "Cost measured",
      ESTIMATED: "Cost estimated",
      UNKNOWN: "Cost source unknown",
      MIXED: "Cost partially measured"
    },
    costIncomplete: "Cost not measured (incomplete)"
  }
},
  messageList: {
  empty: "Ask a question to start the conversation"
},
  agentRegistry: {
  pageTitle: "Agent Registry",
  pageHint: "Register and maintain AI Agents and their data access policies. Reads are open to all authenticated users; writes are restricted to owner department members or admin (see assertCanModify on the backend).",
  columns: {
    code: "Agent Code",
    name: "Name",
    status: "Status",
    triggerType: "Trigger Type",
    responseLatency: "Response Latency",
    dataDomains: "Data Domains",
    dataLayers: "Data Layers",
    owner: "Owner Dept.",
    version: "Version",
    actions: "Actions"
  },
  filter: {
    statusPlaceholder: "Filter by status",
    domainPlaceholder: "Filter by domain (multi)",
    layerPlaceholder: "Filter by layer (single)"
  },
  actions: {
    create: "New Agent",
    refresh: "Refresh",
    edit: "Edit",
    deprecate: "Deprecate",
    delete: "Delete"
  },
  confirmDeprecate: "Mark this Agent as deprecated?",
  confirmDeletePolicy: "Delete this policy?",
  createModal: {
    title: "New Agent",
    ok: "Create",
    cancel: "Cancel"
  },
  editModal: {
    title: "Edit Agent: {code}",
    ok: "Save",
    cancel: "Cancel"
  },
  fields: {
    agentCode: "Agent Code",
    agentCodeRule: "Code must start with uppercase letter and contain only uppercase letters, digits, or underscores",
    agentName: "Agent Name",
    description: "Description",
    triggerType: "Trigger Type",
    responseLatency: "Response Latency",
    status: "Status",
    dataDomains: "Data Domains (multi)",
    dataLayers: "Data Layers (multi)",
    version: "Version",
    dataDomainRule: "Choose from dropdown (PROCUREMENT/QUALITY/LOGISTICS)",
    dataLayerRule: "Choose from dropdown (DIM/DWD/FEATURE)",
    toolName: "Bound Tool",
    toolNamePlaceholder: "Select tool (optional; empty = metadata-only Agent)"
  },
  errors: {
    toolUnknown: "Unknown tool, please refresh the page and retry",
    toolLayerMismatch: "Tool {tool} requires data_layers to include {missing}; please add them first"
  },
  detail: {
    code: "Code",
    description: "Description",
    triggerType: "Trigger Type",
    responseLatency: "Response Latency",
    dataDomains: "Data Domains",
    dataLayers: "Data Layers",
    owner: "Owner Dept."
  },
  policies: {
    title: "Data Access Policies",
    add: "Add Policy",
    saveEdit: "Save Edit",
    cancelEdit: "Cancel",
    dataObject: "Data Object",
    permission: "Permission",
    dataLayer: "Data Layer",
    notes: "Notes",
    dataObjectPlaceholder: "e.g. SUPPLIER",
    dataLayerPlaceholder: "e.g. DWS (optional)",
    notesPlaceholder: "e.g. mask sensitive feature values"
  },
  messages: {
    created: "Agent created",
    updated: "Agent updated",
    deprecated: "Agent deprecated",
    policyAdded: "Policy added",
    policyUpdated: "Policy updated",
    policyDeleted: "Policy deleted",
    listFailed: "Failed to load agent list",
    detailFailed: "Failed to load agent detail",
    createFailed: "Create failed",
    updateFailed: "Update failed",
    deprecateFailed: "Deprecate failed",
    policyAddFailed: "Add policy failed",
    policyUpdateFailed: "Update policy failed",
    policyDeleteFailed: "Delete policy failed"
  },
  aclBanner: "ACL: writes are gated by owner-based ACL. The dev stub grants admin; to test non-admin paths, set X-User-Roles explicitly."
},
  sqlPreview: {
  viewSql: "View SQL",
  copy: "Copy",
  copied: "Copied",
  copiedToast: "SQL copied",
  copyFailedToast: "Copy failed: {message}",
  unknownError: "Unknown error"
},
  chartExport: {
  csv: "Export CSV",
  png: "Export PNG",
  success: "Exported",
  failed: "Export failed: {message}",
  truncated: "Showing the first {count} rows only (the full result is longer)",
  showAll: "Show all {total} items",
  showTopN: "Show top {limit} only"
},
  chatPanel: {
  chartTypes: {
    auto: "Auto",
    table: "Table",
    bar: "Bar Chart",
    hbar: "Horizontal Bar",
    pie: "Pie Chart",
    donut: "Donut Chart",
    line: "Line Chart",
    scatter: "Scatter Plot",
    heatmap: "Heatmap",
    kpi: "KPI Card",
    combo: "Bar + Line",
    waterfall: "Waterfall"
  },
  chartTypePlaceholder: "Chart Type",
  chartTypeAriaLabel: "Chart type",
  modelAutoRoute: "Auto Route",
  modelPlaceholder: "Select model",
  datasourcePlaceholder: "Select data source",
  suggesting: "Searching for similar questions…",
  suggestTitle: "Click to fill this question",
  inputPlaceholder: "Ask a natural language question, or use slash commands: /metric revenue = SUM(order.amount) · /define ClassName · /map property -> Class",
  sendButton: "Send",
  pleaseSelectDatasource: "Please select a data source first"
},
  chat: {
  history: {
    title: "History",
    newChat: "New chat",
    deleteConfirm: "Delete this session?",
    empty: "No history yet",
    loadError: "Failed to load history",
    deleteError: "Failed to delete",
    collapse: "Collapse",
    expand: "Expand",
    messageCount: "{count} messages",
    currentBadge: "Current",
    untitledQuestion: "(untitled)",
    deleteAriaLabel: "Delete this session"
  },
  exportPdf: {
    fullButton: "Export PDF",
    singleButton: "Export this turn",
    fullAriaLabel: "Export current session as PDF",
    singleAriaLabel: "Export this Q&A turn as PDF",
    downloading: "Generating PDF…",
    failed: "PDF export failed: {message}",
    emptySession: "No messages to export"
  },
  hypothesis: {
    title: "Possible causes",
    verify: "Verify",
    driverTooltip: "Field from the data model",
    sqlDetail: "View verification SQL",
    disclaimer: "These are possible explanations based on current data and the data model (not causal conclusions). Send the verification SQL to investigate further.",
    status: {
      pending: "Pending",
      supported: "Supported",
      contradicted: "Contradicted",
      inconclusive: "Inconclusive",
      execution_failed: "Execution failed"
    }
  },
  visual: {
    dataTable: "Data Table",
    chartLoading: "Rendering chart…",
    R00_EMPTY_TABLE: "No rows returned; no chart generated",
    R01_SINGLE_VALUE_KPI: "Single aggregate value shown as a KPI card",
    R01S_SINGLE_ROW_TABLE: "Single-row result shown as a table (one point is not a chart)",
    R02_SHARE_DONUT: "Share breakdown ({rows} items) as a donut chart, with data table",
    R03_SHARE_OVERFLOW_HBAR: "Share breakdown with many items ({rows}) as a horizontal bar chart, with data table",
    R04_TOPN_HBAR: "Top {rows} ranking as a horizontal bar chart, with data table",
    R05_WATERFALL: "Composition breakdown as a waterfall chart, with data table",
    R06_COMBO: "Period-over-period comparison as a combo chart, with data table",
    R07_TREND_LINE: "Time dimension detected; trend shown as a line chart, with data table",
    R08_RELATION_SCATTER: "Two measures related; shown as a scatter chart, with data table",
    R09_MULTIDIM_HEATMAP: "Two-dimension cross-tab shown as a heatmap, with data table",
    R10_MULTIDIM_BAR: "Two-dimension comparison as a grouped bar chart, with data table",
    R11_HBAR_MANY_ROWS: "Many categories ({rows}) shown as a horizontal bar chart, with data table",
    R12S_QUESTION_SHARE_DONUT: "Question asks for a share; shown as a donut chart, with data table",
    R12S_QUESTION_SHARE_HBAR: "Question asks for a share with many items; shown as a horizontal bar chart, with data table",
    R12_CATEGORY_BAR: "Single-dimension comparison as a bar chart, with data table",
    R13_RAW_DETAIL_TABLE: "Raw detail list (no aggregation); shown as a table, no chart",
    R14_DEFAULT_TABLE: "Data shape is not chart-friendly; shown as a table",
    R_FORCED_CLIENT: "Rendered as the requested chart type ({kind}), with data table",
    DEGRADE_SPEC_INVALID: "Data does not meet the requirements for {kind}; downgraded to a table",
    SUMMARY_TEXT_ONLY: "Summary given as text; per-step charts are shown above"
  }
},
  termDictionary: {
  addButton: "Add to Term Dictionary",
  add: "Add",
  openManager: "Term Dictionary",
  managerTitle: "Term Dictionary",
  createTitle: "Add Term",
  empty: "No terms yet",
  created: "Added to term dictionary",
  deleteConfirm: "Delete this term?",
  labels: {
    term: "Term",
    definition: "Definition",
    mappedClassName: "Mapped Class",
    mappedPropertyName: "Mapped Property",
    formulaHint: "Formula / Structure Hint"
  },
  placeholders: {
    term: "e.g. proportion / actual received / ordered quantity",
    definition: "e.g. a value's share of the total",
    mappedClassName: "e.g. PRECEIPTD",
    mappedPropertyName: "e.g. received quantity",
    formulaHint: "e.g. SUM(qty) / SUM(SUM(qty)) OVER ()"
  }
},
  dataQuality: {
  createRule: "New Rule",
  editRule: "Edit Rule",
  ruleCode: "Rule Code",
  ruleCodeAutoHint: "Auto-suggested code: {code} (you may edit)",
  ruleName: "Rule Name",
  sourceClass: "Source Class",
  sourceClassPlaceholder: "Optional: pick class to auto-suggest rule code",
  datasource: "Datasource",
  datasourcePlaceholder: "Select a datasource",
  targetTable: "Target Table",
  targetTablePlaceholder: "Select a data source first",
  targetColumn: "Target Column",
  targetColumnPlaceholder: "Select a table first",
  ruleType: "Rule Type",
  ruleExpression: "Rule Expression",
  threshold: "Threshold (%)",
  severity: "Severity",
  enabled: "Enabled",
  owner: "Owner",
  description: "Description",
  filterType: "Filter by Rule Type",
  ruleTypeLabels: {
    COMPLETENESS: "Completeness",
    VALIDITY: "Validity",
    UNIQUENESS: "Uniqueness",
    CONSISTENCY: "Consistency",
    REFERENTIAL: "Referential",
    TIMELINESS: "Timeliness"
  },
  severityLabels: {
    HIGH: "High",
    MEDIUM: "Medium",
    LOW: "Low",
    INFO: "Info"
  },
  filterRuleName: "Filter by rule name",
  filterDatasource: "Filter by datasource",
  filterClassName: "Filter by class name",
  filterTargetTable: "Filter by target table",
  filterTargetTableDisabled: "Please select a datasource first",
  filterSeverity: "Filter by severity",
  filterEnabled: "Filter by enabled status",
  filterEnabledOptions: {
    all: "All",
    enabled: "Enabled",
    disabled: "Disabled"
  },
  ruleCodePattern: "Code must start with uppercase letter; uppercase letters / digits / underscore only",
  createSuccess: "Rule created",
  updateSuccess: "Rule updated",
  disableSuccess: "Rule disabled",
  tabs: {
    rules: "Rules",
    scores: "Quality Scores"
  },
  evaluate: "Evaluate",
  evaluateBatch: "Batch Evaluate",
  evaluateBatchSelected: "Batch Evaluate ({count} selected)",
  computeScore: "Compute Scores",
  evaluateSuccess: "Evaluation complete",
  evaluateBatchSuccess: "Evaluated {total} rules, {passed} passed",
  evaluateBatchNoEnabled: "No enabled rules in the current list to evaluate",
  evaluateBatchNoSelection: "Please select rules to batch evaluate",
  evaluateBatchHasDisabled: "Skipped {count} disabled rules",
  computeScoreSuccess: "Computed {count} scores",
  evalResult: {
    title: "Evaluation Result",
    ruleCode: "Rule Code",
    ruleType: "Rule Type",
    totalCount: "Total Records",
    passedCount: "Passed",
    passRate: "Pass Rate (%)",
    status: "Status",
    duration: "Duration (ms)",
    message: "Detail",
    pass: "PASS",
    fail: "FAIL"
  },
  batchResult: {
    title: "Batch Evaluation Results",
    exportCsv: "Export CSV",
    saveToHistory: "Save to History",
    savedToHistory: "Saved to history",
    saveFailed: "Save failed (localStorage unavailable)",
    summary: {
      total: "Total",
      passed: "Passed",
      failed: "Failed",
      errored: "Errored"
    },
    columns: {
      ruleCode: "Rule Code",
      ruleType: "Rule Type",
      status: "Status",
      passRate: "Pass Rate",
      total: "Total",
      passed: "Passed",
      duration: "Duration",
      message: "Failure Reason"
    },
    history: {
      button: "History",
      title: "Batch Evaluation History",
      countTitle: "Saved batch evaluation count",
      empty: "No history yet",
      open: "Open"
    }
  },
  scores: {
    title: "Quality Scores",
    targetTable: "Target Table",
    scoreType: "Score Type",
    overallScore: "Overall Score",
    dimensions: {
      completeness: "Completeness",
      validity: "Validity",
      uniqueness: "Uniqueness",
      consistency: "Consistency",
      timeliness: "Timeliness",
      referential: "Referential"
    },
    rulesCount: "Rules",
    evaluatedAt: "Evaluated At",
    duration: "Duration",
    table: "TABLE",
    global: "GLOBAL"
  },
  scoresFilter: {
    table: "Filter by Table",
    scoreType: "Filter by Score Type",
    latestOnly: "Latest Only",
    scopeDatasource: "Scope: Datasource",
    scopeTargetTable: "Scope: Target Table",
    scopeRuleType: "Scope: Rule Type",
    scopeHint: "Leave empty = full compute; 3 fields AND-composed; no match → no write"
  },
  reports: {
    title: "Evaluation Reports",
    newReport: "New Report",
    empty: "No reports yet",
    columns: {
      name: "Name",
      classCount: "Classes",
      ruleCount: "Rules",
      status: "Status",
      createdBy: "Created By",
      timeWindow: "Time Window",
      createdTime: "Created Time",
      actions: "Actions"
    },
    filter: {
      name: "Filter by name",
      classId: "Filter by class",
      ruleId: "Filter by rule",
      createdBy: "Filter by creator",
      dateRange: "Filter by created time"
    },
    actions: {
      view: "View",
      regenerate: "Regenerate",
      delete: "Delete",
      confirmDelete: "Delete report {name}?",
      deleteSuccess: "Report deleted",
      regenerateSuccess: "Snapshot regenerated",
      loadFailed: "Failed to load reports"
    },
    statusLabels: {
      DRAFT: "Draft",
      PUBLISHED: "Published",
      PENDING: "Queued",
      RUNNING: "Evaluating",
      COMPLETED: "Completed",
      FAILED: "Failed"
    },
    create: {
      title: "New Evaluation Report",
      name: "Report Name",
      nameRequired: "Name is required",
      description: "Description",
      classes: "Classes",
      classesRequired: "At least one class required",
      rules: "Rules",
      rulesRequired: "At least one rule required",
      timeWindow: "Time Window",
      tags: "Tags",
      status: "Status",
      submit: "Create",
      success: "Report created",
      failed: "Failed to create report"
    },
    detail: {
      title: "Report Detail",
      backToList: "Back to list",
      sections: {
        basic: "Basic Info",
        summary: "Summary",
        rules: "Rules",
        samples: "Violation Samples"
      },
      fields: {
        id: "Report ID",
        name: "Name",
        description: "Description",
        status: "Status",
        classes: "Classes",
        rules: "Rules",
        timeWindow: "Time Window",
        createdBy: "Created By",
        createdTime: "Created Time",
        owner: "Owner",
        tags: "Tags",
        evaluatedAt: "Evaluated At",
        overallScore: "Overall Score"
      },
      overallStatusLabels: {
        PASS: "Pass",
        FAIL: "Fail",
        PENDING: "Pending"
      },
      kpi: {
        overallScore: "Overall Score",
        ruleCount: "Rule Count",
        passCount: "Pass Count",
        failCount: "Fail Count"
      },
      samplesTable: {
        ruleId: "Rule ID",
        targetTable: "Target Table",
        targetColumn: "Target Column",
        totalViolations: "Total Violations",
        sampleSize: "Sample Size",
        samplePkValues: "Sample PKs",
        samplingFailed: "Sampling Failed",
        moreSamples: "+{count} more",
        capturedAt: "Captured At",
        empty: "No violation samples"
      },
      ruleTable: {
        rule: "Rule",
        type: "Type",
        target: "Target",
        severity: "Severity",
        passRate: "Pass Rate",
        status: "Status",
        ruleFallbackBadge: "System Code",
        ruleFallbackTooltip: "Rule name unavailable (old snapshot has no rule_name field). Regenerate the report to refresh."
      },
      charts: {
        dimensionBar: "Dimension Scores",
        passFailPie: "Rule Pass / Fail",
        trendLine: "Overall Score Trend",
        empty: "No data",
        trendUnavailable: "No historical trend"
      }
    }
  },
  batchCreate: {
    pageTitle: "Bulk Create Rules",
    pageSubtitle: "Configure rules for multiple columns of a class in one go — auto-generate code / name / simple expressions",
    enterButton: "Bulk Create",
    step1: "Basics",
    step2: "Columns & Rules",
    step3: "Review",
    datasourcePlaceholder: "Select datasource",
    classPlaceholder: "Select ontology class",
    tablePlaceholder: "Select target table (fuzzy search)",
    loadingSchema: "Loading datasource schema…",
    loadedSchema: "Loaded N tables",
    selectColumns: "N columns in table, M selected",
    noColumns: "No column info — check datasource connection",
    noTemplateHint: "No auto template — manual input required",
    customBadge: "Custom",
    autoBadge: "Auto",
    previewTitle: "Preview N rules",
    globalEnabled: "Enable all",
    globalThreshold: "Threshold (%)",
    globalSeverity: "Severity",
    globalOwner: "Owner",
    globalDescription: "Description",
    ownerRequired: "Owner is required",
    back: "Back",
    next: "Next",
    cancel: "Cancel",
    save: "Save N",
    saving: "Saving…",
    saveSuccess: "N rules created",
    savePartial: "N created, M failed (see red rows)",
    saveFailed: "Save failed",
    duplicateName: "Duplicate rule name",
    duplicateCode: "Rule code already exists — regenerate",
    invalidExpression: "Expression validation failed",
    goStep2: "Next: pick columns",
    goStep3: "Next: review"
  }
},
  lineage: {
  page: {
    title: "Data Lineage",
    tabs: {
      graph: "Graph",
      manage: "Manage"
    }
  },
  filter: {
    layers: "Layer filter",
    objects: "Object filter",
    objectPlaceholder: "Filter by object (e.g., PORDER)",
    summary: "{selected}/{total} layers, {objects} objects selected, showing {edges} of {allEdges} edges"
  },
  empty: {
    noData: "No lineage data yet. Create some via Ontology management or /api/v1/lineage/edges.",
    filteredOut: "No edges match the current filter. Try adjusting the layer or object selection."
  },
  extract: {
    button: "Auto-extract Lineage",
    created: "Extraction done: {count} new lineage edge(s) added",
    noNew: "Lineage is up to date — no new edges this run"
  },
  manage: {
    newButton: "New Edge",
    editTitle: "Edit Edge",
    createTitle: "New Edge",
    deleteConfirm: "Delete this lineage edge?",
    createSuccess: "Edge created",
    updateSuccess: "Edge updated",
    deleteSuccess: "Edge deleted",
    listFailed: "Failed to load edge list",
    columns: {
      id: "ID",
      sourceLayer: "Source Layer",
      sourceSystem: "Source System",
      sourceObject: "Source Object",
      sourceField: "Source Field",
      targetLayer: "Target Layer",
      targetSystem: "Target System",
      targetObject: "Target Object",
      targetField: "Target Field",
      transformationRule: "Transform Rule",
      refreshFrequency: "Refresh",
      owner: "Owner",
      description: "Description",
      isActive: "Status",
      createdTime: "Created At",
      actions: "Actions"
    },
    form: {
      sourceLayer: "Source Layer",
      sourceSystem: "Source System",
      sourceObject: "Source Object",
      sourceField: "Source Field (optional)",
      targetLayer: "Target Layer",
      targetSystem: "Target System",
      targetObject: "Target Object",
      targetField: "Target Field (optional)",
      transformationRule: "Transform Rule (optional)",
      refreshFrequency: "Refresh",
      owner: "Owner (optional)",
      description: "Description (optional)"
    },
    placeholders: {
      sourceSystem: "e.g. THBI",
      sourceObject: "e.g. DWD_SUPPLIER",
      sourceField: "Leave empty for table-level lineage",
      targetSystem: "e.g. THBI",
      targetObject: "e.g. ADS_SUPPLIER_360",
      targetField: "Leave empty for table-level lineage",
      transformationRule: "e.g. SUM / JOIN / FILTER",
      owner: "e.g. procurement",
      description: "Business meaning of this edge"
    }
  }
},
  entityMapping: {
  id: "ID",
  entityType: "Entity Type",
  enterpriseKey: "Enterprise Key",
  enterpriseCode: "Enterprise Code",
  sourceSystem: "Source System",
  sourceKey: "Source Key",
  sourceCode: "Source Code",
  matchRule: "Match Rule",
  effectiveDate: "Effective Date",
  expiryDate: "Expiry Date",
  filterType: "Filter by Entity Type",
  createMapping: "New Mapping",
  editMapping: "Edit Mapping",
  createSuccess: "Mapping created",
  updateSuccess: "Mapping updated",
  deleteConfirm: "Delete this code mapping?",
  datePattern: "Date must be YYYY-MM-DD",
  datePlaceholder: "YYYY-MM-DD",
  owner: "Owner Dept.",
  ownerTooltip: "Empty = admin only; otherwise the listed dept can modify",
  ownerPlaceholder: "e.g. procurement",
  bulkImport: "Bulk Import",
  bulkImportTitle: "Bulk Import Entity Mappings",
  bulkImportEmpty: "No valid rows to import",
  bulkImportTooLarge: "Max 1000 rows per batch",
  bulkImportSample: "Load sample",
  bulkImportClear: "Clear",
  bulkImportSubmit: "Import",
  bulkImportImporting: "Importing"
},
  forms: {
  required: "Required",
  embeddingProviders: {
    columns: {
      id: "ID",
      name: "Name",
      type: "Type",
      baseUrl: "Base URL",
      modelName: "Model Name",
      dimension: "Dimension",
      status: "Status",
      actions: "Actions"
    },
    addButton: "Add Service",
    deactivateConfirm: "Are you sure you want to deactivate this service?",
    addModalTitle: "Add Service",
    editModalTitle: "Edit Service",
    labels: {
      name: "Name",
      providerType: "Type",
      baseUrl: "Base URL",
      modelName: "Model Name",
      dimension: "Output Dimension",
      dimensionHint: "Must match the Milvus collection dimension (currently 1024)",
      apiKey: "API Key",
      apiKeyKeep: "API Key (leave blank to keep unchanged)"
    },
    placeholders: {
      name: "e.g. Ollama bge-m3",
      baseUrl: "e.g. http://localhost:11434/v1",
      modelName: "e.g. bge-m3:latest",
      apiKey: "Leave blank for local auth-free services"
    }
  },
  modelConfig: {
    columns: {
      id: "ID",
      modelName: "Model Name",
      provider: "Provider",
      capabilityType: "Capability",
      apiEndpoint: "API Endpoint",
      inputCost: "Input Cost/1k",
      outputCost: "Output Cost/1k",
      weight: "Weight",
      costThreshold: "Cost Threshold",
      status: "Status",
      actions: "Actions"
    },
    addButton: "Add Model",
    deactivateConfirm: "Are you sure you want to deactivate this model?",
    addModalTitle: "Add Model",
    editModalTitle: "Edit Model",
    labels: {
      modelName: "Model Name",
      provider: "Provider",
      capabilityType: "Capability",
      apiEndpoint: "API Endpoint",
      apiKey: "API Key",
      apiKeyKeep: "API Key (leave blank to keep unchanged)",
      costPer1KInput: "Input Cost/1k ($)",
      costPer1KOutput: "Output Cost/1k ($)",
      maxInputTokens: "Max Input Tokens",
      weight: "Routing Weight",
      costThreshold: "Cost Threshold ($)",
      temperature: "Temperature",
      disableThinking: "Disable reasoning-model thinking"
    },
    hints: {
      capabilityType: "Decides the routing pool: fallback stays inside the same capability (a chat model never falls back to an embedding model)."
    },
    placeholders: {
      modelName: "e.g. gpt-4o-mini / deepseek-chat / qwen2.5:7b",
      apiEndpoint: "https://api.openai.com/v1 or http://localhost:11434",
      apiKey: "sk-...",
      temperature: "Leave empty to use default 0.0"
    }
  },
  datasource: {
    columns: {
      id: "ID",
      name: "Name",
      type: "Type",
      host: "Host",
      port: "Port",
      databaseName: "Database / Service",
      username: "Username",
      isDefault: "Default",
      status: "Status",
      visibleRoles: "Visible roles",
      everyone: "Everyone",
      actions: "Actions",
      default: "Default"
    },
    addButton: "Add Data Source",
    addModalTitle: "Add Data Source",
    editModalTitle: "Edit Data Source",
    testConnection: "Test Connection",
    setAsDefault: "Set as Default",
    deleteConfirm: "Are you sure you want to delete this data source?",
    labels: {
      name: "Name",
      type: "Type",
      host: "Host",
      port: "Port",
      databaseName: "Database / Service",
      oracleVersion: "Oracle Version",
      username: "Username",
      password: "Password",
      passwordKeep: "Password (leave blank to keep unchanged)",
      description: "Description",
      visibleRoles: "Visible roles"
    },
    placeholders: {
      name: "e.g. ZJTH-Oracle / RuoYi-MySQL",
      host: "IP or domain",
      databaseName: "PG/MySQL: database name; Oracle: service_name",
      oracleVersion: "Leave blank for 12c+ (FETCH FIRST)",
      password: "Connection password",
      passwordKeep: "Leave blank to keep unchanged",
      description: "Optional",
      visibleRoles: "Leave empty for everyone"
    },
    visibleRolesHint: "Leave empty to make it visible to everyone; when set, only the selected roles can see it (admins always see every data source).",
    tooltips: {
      oracleVersion: "Determines pagination syntax: 11g and below use ROWNUM, 12c and above use FETCH FIRST. Defaults to 12c+ if not selected."
    },
    validation: {
      portRange: "Port must be between 1 and 65535"
    }
  },
  ontology: {
    tabs: {
      classes: "Classes",
      properties: "Properties",
      metrics: "Metrics",
      joins: "Joins",
      semanticRelations: "Semantic Relations"
    },
    addClassButton: "Add Class",
    addClassModalTitle: "Add Class",
    editClassModalTitle: "Edit Class",
    addPropertyButton: "Add Property",
    addPropertyModalTitle: "Add Property",
    editPropertyModalTitle: "Edit Property",
    addMetricButton: "Add Metric",
    addMetricModalTitle: "Add Metric",
    editMetricModalTitle: "Edit Metric",
    addJoinButton: "Add Join",
    addJoinModalTitle: "Add Join",
    joinOnlyForeignKeys: "Foreign keys only (auto-inferred)",
    joinOnlyForeignKeysHint: "Edges auto-inferred during local import (declared FK / Sage X3 name convention) are marked as foreign keys. Review, delete, or recreate them here.",
    versionsModalTitle: "Version History: {name}",
    semanticSearchTab: "Semantic Search",
    semanticResultsCardTitle: "Semantic Search Results",
    semanticSearchPlaceholder: "Semantic search: e.g. Customer Revenue",
    deleteConfirm: "Are you sure you want to delete?",
    syncEmbedding: "Sync Vector",
    syncMissingEmbeddings: "Backfill Missing Vectors",
    syncEmbeddingSuccess: "Vector synced for class \"{name}\"",
    syncMissingNone: "Class and property vectors are complete ({total} classes / {propTotal} properties), nothing to backfill",
    syncMissingSuccess: "Backfill complete: {classSynced} classes, {propSynced} properties",
    syncMissingPartial: "Backfill complete: {synced} succeeded, {failed} failed (see backend logs)",
    syncGraphButton: "Backfill Graph",
    syncGraphNone: "Graph is consistent with ontology data, nothing to backfill",
    syncGraphSuccess: "Graph backfill complete: {classes} classes, {properties} properties, {edges} edges",
    syncGraphPartial: "Graph backfill complete: {synced} succeeded, {failed} failed (see backend logs)",
    showDeleted: "Show deleted",
    restore: "Restore",
    restoreConfirm: "Restore this class? It will reappear in the list and become editable.",
    restored: "Class restored",
    statusActive: "Active",
    statusDeleted: "Deleted",
    classColumns: {
      id: "ID",
      className: "Class Name",
      classAlias: "Alias",
      version: "Version",
      validFrom: "Effective Since",
      parentClassId: "Parent Class",
      sourceTable: "Data Table",
      objectType: "Object Type",
      objectOwner: "Owner Dept./Person",
      description: "Description",
      actions: "Actions",
      status: "Status",
      versionTag: "v{version}",
      versionCurrentTag: "v{version} current"
    },
    propertyColumns: {
      id: "ID",
      classId: "Class",
      propertyName: "Property Name",
      propertyAlias: "Alias",
      dataType: "Data Type",
      sourceColumn: "Source Column",
      unit: "Unit",
      flags: "Flags",
      actions: "Actions"
    },
    propertyEmptyHint: "Hint: Please create an ontology class in the 'Classes' tab first, then add properties.",
    metricColumns: {
      id: "ID",
      metricName: "Metric Name",
      metricAlias: "Alias",
      formula: "Formula",
      aggFunction: "Aggregation Function",
      targetClassId: "Target Class",
      dimensionDefaults: "Default Dimensions",
      actions: "Actions",
      metricTypeColumn: "Metric type",
      aggregationOrderColumn: "Aggregation order",
      executionSourceColumn: "Execution source"
    },
    versionColumns: {
      version: "Version",
      validFrom: "Effective",
      validTo: "Expires",
      description: "Description"
    },
    joinColumns: {
      id: "ID",
      source: "Source → Target",
      sourceColumns: "Source Columns",
      targetColumns: "Target Columns",
      joinType: "Join Type",
      relationType: "Origin",
      description: "Description",
      actions: "Actions"
    },
    joinLabels: {
      sourceClassId: "Source Class",
      sourceColumns: "Source Columns (comma-separated)",
      targetClassId: "Target Class",
      targetColumns: "Target Columns (comma-separated)",
      joinType: "Join Type",
      relationType: "Origin",
      description: "Description"
    },
    joinPlaceholders: {
      sourceClassId: "Select source class",
      targetClassId: "Select target class",
      sourceColumns: "e.g. BPTNUM_0",
      targetColumns: "e.g. BPRNUM_0",
      description: "e.g. receipt supplier no. links to supplier master"
    },
    addSemanticRelationButton: "Add Semantic Relation",
    addSemanticRelationModalTitle: "Add Semantic Relation",
    backfillRelationsButton: "Backfill Relations",
    backfillRelationsHint: "Sync all locally-imported JOIN edges into the graph, and backfill ref_class_id for foreign-key properties with no target class, per Sage X3 reference column-name conventions. Idempotent on re-run. Note: manually declared semantic relations are NOT re-synced here — if an edge was lost because Neo4j was unreachable at creation, delete and re-declare it once Neo4j is back.",
    backfillRelationsConfirm: "Sync all JOINs into the graph and backfill foreign-key target classes. Continue?",
    backfillRelationsSuccess: "Synced {syncedJoins} JOIN(s), backfilled {backfilledReferences} reference(s)",
    batchRelations: {
      button: "Batch Relations",
      modalTitle: "Batch Relation Engine",
      subtitle: "Build relations in bulk — pick one or more actions; for relations that already exist choose Skip or Overwrite. This only mutates the JOIN / semantic-relation catalog and the graph, never class or property definitions.",
      syncGraph: "Sync Ontology to Graph",
      syncGraphHint: "Upsert every live PG class/property as Neo4j Class/Property nodes plus HAS_PROPERTY / REFERENCES edges (idempotent; for graph backfill / reconciliation)",
      inferJoins: "Infer Physical Joins from Shared Columns",
      inferJoinsHint: "Infer JOIN candidates from Sage X3 reference column-name conventions plus generic shared columns where at least one side is a primary key; boilerplate columns are skipped. Preview before running.",
      applyManifest: "Apply Relation Manifest",
      applyManifestHint: "Add/update JOINs and semantic relations from a manifest; duplicates follow the conflict policy below",
      onConflictLabel: "Conflict policy (existing relations)",
      conflictSkip: "Skip (keep as-is)",
      conflictOverwrite: "Overwrite (update differing fields)",
      sourceLabel: "Manifest source",
      jsonLabel: "JSON",
      csvLabel: "CSV",
      csvKindLabel: "CSV list kind",
      jsonPlaceholder: "Paste manifest JSON, e.g. {\"joins\":[{\"sourceClassId\":1,\"sourceColumns\":[\"A_0\"],\"targetClassId\":2,\"targetColumns\":[\"A_0\"]}],\"relations\":[{\"sourceClassId\":1,\"targetClassId\":2,\"relationType\":\"SUPPLIES\",\"description\":\"…\"}]}",
      uploadHint: "Click or drag a CSV file here",
      uploadExtra: "File must include headers: sourceClassName,targetClassName,relationType,description (or sourceColumns/targetColumns)",
      templateJoins: "Download JOIN template",
      templateRelations: "Download semantic-relation template",
      csvParsed: "Parsed {n} manifest row(s); class names resolved to IDs",
      csvHasErrors: "CSV has {n} row error(s) (unknown class name, etc.); those rows were skipped",
      preview: "Preview",
      execute: "Execute",
      selectActionFirst: "Select at least one action",
      manifestRequired: "Apply Manifest requires JSON or an uploaded CSV",
      jsonInvalid: "Invalid JSON: {detail}",
      previewTitle: "Preview (read-only)",
      resultTitle: "Execution result",
      inferredTitle: "Inferred JOIN candidates",
      inferredBy: "Inferred by",
      inferredByConvention: "X3 naming convention",
      inferredBySharedColumn: "Shared column (one side PK)",
      colSource: "Source class",
      colTarget: "Target class",
      colColumns: "Join columns",
      emptyInferred: "No shared-column joins matched the inference rules",
      graphCountsTitle: "Graph sync counts",
      syncGraphCounts: "Classes {classes} · Properties {properties} · HAS_PROPERTY {hasPropertyEdges} · REFERENCES {referenceEdges}",
      joinsLabel: "Physical joins",
      relationsLabel: "Semantic relations",
      countCreated: "Created {n}",
      countSkipped: "Skipped {n}",
      countOverwritten: "Overwritten {n}",
      emptyCounts: "Nothing to process (all hits were skipped or the manifest is empty)",
      errorsTitle: "Errors ({n})",
      successToast: "Batch execution complete",
      noChangeToast: "Complete: no changes (all were skipped)"
    },
    semanticRelationColumns: {
      id: "ID",
      source: "Source → Target",
      relationType: "Relation Type",
      description: "Description",
      actions: "Actions"
    },
    semanticRelationLabels: {
      sourceClassId: "Source Class",
      targetClassId: "Target Class",
      relationType: "Relation Type",
      description: "Description"
    },
    semanticRelationPlaceholders: {
      sourceClassId: "Select source class",
      targetClassId: "Select target class",
      description: "e.g. supplier supplies the goods a receipt references"
    },
    searchColumns: {
      type: "Type",
      name: "Name",
      alias: "Alias",
      description: "Description",
      score: "Similarity"
    },
    classLabels: {
      className: "Class Name",
      classAlias: "Alias",
      sourceTable: "Data Table",
      parentClassId: "Parent Class (Inheritance)",
      objectType: "Object Type",
      objectOwner: "Owner Dept./Person",
      description: "Description"
    },
    classPlaceholders: {
      className: "e.g. Customer / Order / Product",
      classAlias: "e.g. Customer / Order / Product",
      sourceTable: "e.g. t_customer / t_order",
      parentClassId: "Optional — select a parent class to inherit semantics",
      objectType: "Master / Transaction / Reference / Event",
      objectOwner: "e.g. Procurement Dept. / Master Data Team",
      description: "Class description"
    },
    propertyLabels: {
      classId: "Class",
      propertyName: "Property Name",
      propertyAlias: "Alias",
      dataType: "Data Type",
      sourceColumn: "Source Column",
      unit: "Unit",
      unitHint: "Unit of measure for numeric fields (e.g. pcs / ton / CNY). Leave blank if undefined; chat output will prompt for it.",
      isPrimaryKey: "Primary Key",
      isForeignKey: "Foreign Key",
      refClassId: "Referenced Class",
      refClassIdHint: "The ontology class this foreign key points to. The schema text renders it as [FK → target class] so the LLM knows which table this column can join to.",
      refClassIdWarning: "Setting a foreign key does not create the JOIN edge — maintain them separately, otherwise connectivity validation fails.",
      refClassRequired: "Select a referenced class when the foreign key is checked",
      refClassPlaceholder: "Select the class this foreign key points to"
    },
    propertyPlaceholders: {
      classId: "Select an ontology class",
      propertyName: "e.g. customer_name / order_id",
      propertyAlias: "e.g. Customer Name / Order ID",
      sourceColumn: "Database column name",
      unit: "e.g. pcs / ton / CNY"
    },
    metricLabels: {
      metricName: "Metric Name",
      metricAlias: "Alias",
      aggFunction: "Aggregation Function",
      targetClassId: "Target Class",
      formula: "Formula",
      dimensionDefaults: "Default Dimensions (optional)",
      metricType: "Metric type",
      aggregationOrder: "Aggregation order",
      executionSource: "Execution source",
      numeratorAgg: "Numerator aggregation",
      numeratorExpr: "Numerator expression",
      numeratorFilter: "Numerator filter",
      denominatorAgg: "Denominator aggregation",
      denominatorExpr: "Denominator expression",
      denominatorFilter: "Denominator filter",
      grainKeys: "Grain keys",
      filterExpression: "Global filter",
      timeGrain: "Time grain",
      timeColumn: "Time column",
      owner: "Technical caliber owner",
      status: "Metric status"
    },
    metricPlaceholders: {
      targetClassId: "Optional",
      metricName: "e.g. sales_amount / order_count",
      metricAlias: "e.g. Revenue / Order Count",
      formula: "e.g. SUM(order_amount) / COUNT(DISTINCT customer_id)",
      dimensionDefaults: "Format: region:East,product:Phone",
      numeratorExpr: "e.g. QTY",
      numeratorFilter: "e.g. STATUS = 'OK'",
      denominatorExpr: "e.g. AMOUNT",
      denominatorFilter: "e.g. STATUS = 'OK'",
      grainKeys: "Press Enter to add, e.g. plant_code",
      filterExpression: "Global filter predicate",
      timeGrain: "Select time grain (optional)",
      timeColumn: "e.g. ORDER_DATE",
      owner: "Technical caliber owner"
    },
    metricHints: {
      publishGateNotice: "Publishing goes through the gate: it is rejected when the metric's structured caliber is incomplete or conflicts with linked KPIs, and the missing items are listed."
    },
    classOptionLabel: "{name} ({alias})",
    classOptionLabelNoAlias: "{name}",
    filter: {
      reset: "Reset"
    }
  },
  usage: {
    columns: {
      lastQuestion: "Last Question",
      sessionId: "Session ID",
      totalRequests: "Requests",
      totalTokens: "Tokens",
      totalCost: "Cost($)",
      lastRequestTime: "Last Activity",
      requestTime: "Time",
      purpose: "Purpose",
      modelName: "Model",
      promptTokens: "Prompt",
      completionTokens: "Completion",
      costSource: "Cost source",
      actions: "Total"
    },
    costSource: {
      measured: "Measured",
      estimated: "Estimated",
      unknown: "Unknown"
    },
    globalCards: {
      sessions: "Sessions",
      requests: "Requests",
      totalTokens: "Total Tokens",
      totalCost: "Total Cost($)"
    },
    detailCards: {
      requests: "Requests",
      totalTokens: "Total Tokens",
      totalCost: "Total Cost($)"
    },
    trendCards: {
      tokenTrend: "Token Trend (Last 30 Days)",
      modelDistribution: "Model Usage Distribution"
    },
    detailCardTitle: "Session Usage: {sessionId}",
    byModelSummary: "By Model",
    byModelRow: "{requests} requests · {totalTokens} tokens · ${cost}",
    chartLegendTokens: "Tokens"
  },
  serviceStatus: {
    services: {
      postgresql: "PostgreSQL Metadata DB",
      neo4j: "Neo4j Graph DB",
      milvus: "Milvus Vector DB",
      embedding: "Embedding Service"
    },
    status: {
      up: "Healthy",
      down: "Down",
      notConfigured: "Not Configured"
    },
    latency: "Latency {ms} ms",
    checkedAt: "Checked at {time}"
  }
},
  localImport: {
  steps: {
    schema: "Select Schema",
    rule: "Rule Config",
    preview: "Preview & Confirm",
    confirm: "Import Done"
  },
  confirmImport: "Confirm Import",
  schema: {
    loading: "Loading schemas…",
    loadFailed: "Failed to load schemas. Check datasource connectivity and retry.",
    selectLabel: "Schema (Oracle owner)",
    placeholder: "Select a schema to browse tables",
    ownerCount: "{count} schemas total",
    hint: "Only tables under the selected schema (Oracle owner) are shown; Next stays disabled until one is chosen."
  },
  initPage: {
    title: "Local Data Initialization",
    datasourceLabel: "Data Source",
    startButton: "Start Import",
    noDatasource: "No usable data source. Create & test one on the Data Sources page first.",
    loadFailed: "Failed to load data sources. Please retry later."
  },
  confirm: {
    errorTitle: "Import completed with errors",
    errorSummary: "Created {createdClasses} classes, {createdProperties} properties, {createdJoins} joins; {errorCount} failed",
    errorType: "Type",
    errorName: "Name",
    errorMessage: "Message"
  },
  preview: {
    sourceTable: "Source Table",
    className: "Class Name",
    propertyCount: "Properties",
    searchPlaceholder: "Search table/class name",
    selectFiltered: "Select all filtered",
    selectedCount: "{count} of {total} tables selected",
    joinsTitle: "Relationships",
    joinCount: "{count} selected",
    joinSource: "Source table.column",
    joinTarget: "Target table.column",
    joinType: "Join",
    relationType: "Relation",
    inferredBy: "Inferred by",
    inferredByDeclaredFk: "Declared FK",
    inferredByNameConvention: "Name convention",
    tombstonedAlert: "The following tables conflict with a soft-deleted class",
    tombstonedAlertItem: "soft-deleted at {when}",
    tombstonedAlertOccupiedBy: "occupied by class {name} (id={id})",
    tombstonedAlertTableOnly: "(same source table only — the class name is free, so importing still works)",
    tombstonedAlertUnknown: "(the backend did not report whether the class name is taken — confirmed at execution time)",
    status: "Status",
    tombstoneTag: "Occupied by a deleted class",
    tombstoneRowHint: "tombstone id={id} · deleted at {when}",
    tombstoneTooltip: "Class name {name} is occupied by a deleted class (id={id}, deleted at {when}). Enable \"Show deleted\" on the Ontology page, restore it (requires membership of its owning department or admin), then rename it to release the class name (renaming requires ontology admin permission); or use a different class name.",
    tombstoneCheckboxDisabled: "Class name {name} is occupied by a soft-deleted class (id={id}), so this row cannot be selected. Enable \"Show deleted\" on the Ontology page, restore it (requires membership of its owning department or admin), then rename it to release the name (renaming requires ontology admin permission); or use a different class name.",
    tombstoneTableOnlyTag: "Soft-deleted class on the same table",
    tombstoneTableOnlyHint: "tombstone id={id} · deleted at {when}",
    tombstoneTableOnlyTooltip: "The deleted class {name} (id={id}, deleted at {when}) uses the same source table but a different class name ⇒ it does not block this import.",
    tombstoneUnknownTooltip: "The deleted class {name} (id={id}, deleted at {when}) uses the same source table; the backend did not report whether the class name is taken ⇒ confirmed at execution time.",
    nameTakenAlert: "The class names of the following tables are already taken by existing classes",
    nameTakenAlertItem: "taken by existing class {name} (id={id})",
    nameTakenTag: "Class name already taken",
    nameTakenRowHint: "occupying class id={id}",
    nameTakenTooltip: "Class name {name} is already taken by an existing class (id={id}). Rename or delete that class on the Ontology page (renaming/deleting requires ontology admin permission), or use a different class name.",
    nameTakenCheckboxDisabled: "Class name {name} is already taken by an existing class (id={id}), so this row cannot be selected. Rename or delete that class on the Ontology page (renaming/deleting requires ontology admin permission), or use a different class name.",
    nameTakenUnknownTag: "Same name as an existing class, to be confirmed",
    nameTakenUnknownTooltip: "The existing class {name} (id={id}) has the same name as this table; the backend did not report whether the class name is taken ⇒ confirmed at execution time."
  },
  config: {
    selectTablesTitle: "Select tables to import",
    tableName: "Table Name",
    columnCount: "Columns",
    searchPlaceholder: "Search table name",
    selectFiltered: "Select all filtered",
    selectedCount: "{count} of {total} tables selected",
    noTableHint: "No table selected: check the tables to import above first (searchable). Column-level selection appears when exactly one table is selected.",
    multiModeHint: "Multiple tables selected: all columns of each table will be imported. To import only some columns, select a single table.",
    singleModeTitle: "Columns to import from {table}",
    columnChosenCount: "{chosen} of {total} columns selected",
    joinInferenceTitle: "Auto-infer relationships",
    inferDeclaredFk: "Declared foreign keys",
    inferNameConvention: "Sage X3 name convention",
    schemaLoadWarn: "Schema failed to load. Check datasource connectivity and retry."
  }
},
  kpiCatalog: {
  title: "KPI Catalog",
  newButton: "New KPI",
  createTitle: "New KPI",
  editTitle: "Edit KPI",
  deleteConfirm: "Delete this KPI?",
  syncAllButton: "Sync vector & graph",
  resyncButton: "Re-sync",
  syncAllNone: "Nothing missing: vectors and graph are already up to date",
  syncAllDone: "Sync done: {vector} vectors and {graph} graph nodes added",
  syncAllPartial: "Sync done but {failed} items failed; see backend logs",
  syncAllFailed: "Sync failed, please retry later",
  resyncDone: "{code} re-synced",
  resyncFailed: "Re-sync failed, please retry later",
  resyncNotPublished: "Only KPIs in PUBLISHED status get vectors",
  columns: {
    kpiCode: "KPI Code",
    kpiName: "KPI Name",
    businessDefinition: "Business Definition",
    formula: "Formula",
    numerator: "Numerator",
    denominator: "Denominator",
    grain: "Grain",
    unit: "Unit",
    dataSource: "Data Source",
    datasourceId: "Bound Data Source",
    owner: "Owner",
    metricId: "Linked Metric",
    version: "Version",
    status: "Status",
    actions: "Actions"
  },
  labels: {
    kpiCode: "KPI Code",
    kpiName: "KPI Name",
    businessDefinition: "Business Definition",
    formula: "Formula",
    numerator: "Numerator",
    denominator: "Denominator",
    grain: "Grain",
    timeGrain: "Time grain",
    unit: "Unit",
    dataSource: "Data Source",
    datasourceId: "Bound Data Source",
    metricId: "Linked Ontology Metric",
    semanticKeywords: "Semantic Keywords",
    matchThreshold: "Match Threshold",
    grainKeys: "Structured Grain Keys",
    numeratorColumns: "Numerator Columns",
    denominatorColumns: "Denominator Columns",
    owner: "Owner",
    version: "Version",
    status: "Status"
  },
  placeholders: {
    kpiName: "e.g. Supplier On-Time Delivery Rate",
    businessDefinition: "Governance-level definition",
    formula: "e.g. COUNT(received<=order)/COUNT(*)",
    numerator: "Numerator description",
    denominator: "Denominator description",
    grain: "e.g. Supplier+Month",
    timeGrain: "Select time grain (optional)",
    unit: "e.g. %, days, CNY",
    dataSource: "e.g. DWS_SUPPLIER_MONTHLY",
    datasourceId: "Select the data source this KPI is computed from",
    metricId: "Select the ontology metric this KPI is linked to",
    semanticKeywords: "Press Enter to add, e.g. on-time delivery",
    matchThreshold: "Between 0 and 1, default 0.75",
    grainKeys: "Press Enter to add, e.g. supplier_code",
    numeratorColumns: "Press Enter to add, e.g. QTY",
    denominatorColumns: "Press Enter to add, e.g. AMOUNT",
    owner: "Owner dept./person"
  },
  validation: {
    matchThresholdRange: "Enter a value between 0 and 1"
  },
  unbound: "Unbound",
  suggestions: {
    hint: "Suggested data source: {name}",
    apply: "Apply",
    reasons: {
      legacy_name_exact: "Based on: legacy data-source text exactly matches the data source name",
      legacy_name_fuzzy: "Based on: legacy data-source text partially matches the data source name",
      legacy_table_exact: "Based on: a table name in the legacy Data Source text exists in this data source",
      ontology_table: "Based on: the linked ontology metric's class table exists in this data source"
    }
  },
  technical: {
    unlinked: "No metric linked"
  }
},
  kpiGovernance: {
  title: "KPI Governance Dashboard",
  adminOnly: "Administrators only",
  adminOnlyHint: "The governance dashboard exposes publish gates and three-store sync health; admin only.",
  loadFailed: "Failed to load the governance dashboard. Please retry.",
  kpiStatusTitle: "KPI Status Breakdown",
  kpiTotal: "Total KPIs",
  metricsTitle: "Metric Breakdown",
  metricsTotal: "Total Metrics",
  reconcileTitle: "Reconcile (last {days} days)",
  mismatchCount: "Mismatches",
  unknownCount: "Unknown",
  passCount: "Pass Records",
  passCountHint: "Pass Records shows persisted degraded passes only (clean passes are not audited) — this is not a pass rate.",
  lastMismatchAt: "Last mismatch at (UTC)",
  reconcileError: "Reconcile query failed: {error}",
  runtimeTitle: "Runtime Routing (last {days} days)",
  runtimeTotal: "KPI route events",
  runtimeHitRate: "Events / answers (approx.)",
  runtimeChatAnswers: "Chat answers",
  runtimeHitRateHint: "Approximate hit rate = KPI route events ÷ chat assistant answers in the window (events per answer); the precise matcher hit rate comes from the 50-question corpus.",
  runtimeDegradedReasons: "Degradation reasons (top 5)",
  runtimeNoDegraded: "No degradation recorded",
  runtimeNoEvents: "No route events in window",
  runtimeError: "Runtime stats query failed: {error}",
  syncHealthTitle: "Three-Store Sync Health",
  publishedKpiCount: "PG published KPIs",
  milvusKpiCount: "Milvus vectors",
  neo4jKpiCount: "Neo4j graph nodes",
  syncKpiTotal: "Total KPIs",
  syncHealthError: "Sync health query failed: {error}",
  gatesTitle: "Governance Gates",
  publishGate: "Publish gate",
  tierA: "Tier A compiler",
  syncGate: "Vector/graph sync",
  enabled: "On",
  disabled: "Off",
  generatedAt: "Generated at (UTC): {time}"
},
  feature: {
  newButton: "New Feature",
  createTitle: "New Feature",
  editTitle: "Edit Feature",
  deleteConfirm: "Delete this feature?",
  compute: "Compute",
  computeAll: "Compute All",
  computeDone: "Computed {rows} rows",
  computeAllDone: "Computed {count} features, {rows} rows total",
  values: "Values",
  valuesTitle: "Feature Values - {name}",
  aclBanner: "Permission note: PUT/DELETE on this page is gated by an owner-based ACL (see the Owner column). In stub auth mode the default user has the admin role and can edit every row; to exercise the non-admin path, explicitly set the X-User-Roles header.",
  aclForbiddenTitle: "Permission denied",
  aclForbiddenBody: "The backend ACL rejected the request: only members of the Owning department or users with the admin role can modify this entry. Contact the owner department, or set X-User-Roles=admin in dev mode only.",
  aclForbiddenDetailLabel: "Backend response:",
  columns: {
    featureName: "Feature Name",
    featureAlias: "Alias",
    entityType: "Entity Type",
    refreshFrequency: "Refresh",
    unit: "Unit",
    owner: "Owner",
    version: "Version",
    status: "Status",
    isEnabled: "Enabled",
    actions: "Actions"
  },
  labels: {
    featureName: "Feature Name",
    featureAlias: "Alias",
    featureDefinition: "Definition",
    entityType: "Entity Type",
    calculationLogic: "Calculation Logic (read-only SELECT)",
    windowSize: "Window",
    refreshFrequency: "Refresh",
    unit: "Unit",
    version: "Version",
    status: "Status",
    isEnabled: "Enabled",
    datasourceId: "Data Source"
  },
  placeholders: {
    featureName: "e.g. SUPPLIER_OTD_3M",
    featureAlias: "e.g. Supplier 3M OTD",
    featureDefinition: "Business meaning of the feature",
    calculationLogic: "SELECT supplier_code AS entity_key, AVG(otd_rate) AS value FROM DWS GROUP BY supplier_code",
    windowSize: "e.g. 3M / YTD / 12M",
    unit: "e.g. %, days, score",
    datasourceId: "Pick a business data source (default THBI)"
  },
  valueColumns: {
    entityKey: "Entity Key",
    value: "Value",
    valueText: "Text Value",
    validAt: "Valid At",
    computedAt: "Computed At"
  }
},
  datasource: {
  importToOntology: "Import to Ontology",
  cacheSchema: "Cache Schema",
  introspectProgress: "Caching schema: {done}/{total} tables",
  introspectCounting: "Counting tables…",
  introspectFailed: "Caching failed — check the datasource connection",
  introspectConnectionLost: "Lost connection to the server. Check your network and retry.",
  introspectExpired: "The introspection job has expired. Please start it again.",
  layers: {
    action: "Data Layers",
    title: "Data Layers — {{name}}",
    notCached: "Schema not cached yet for this datasource, the result below is empty. Run \"Cache Schema\" first.",
    totalTables: "Cached tables: {{count}}",
    noLayerData: "No classified tables",
    layer: "Data Layer",
    tableCount: "Tables",
    unknownTables: "Tables with unrecognized prefix: {{count}}"
  },
  tableAcl: {
    action: "Table Permissions",
    title: "Table Permissions — {{name}}",
    unionHint: "Grants from roles, users and organizations are UNIONED: access is allowed if any subject grants it; a user grant never overrides a role grant.",
    switchLabel: "Filter tables by grants (when on, unauthorized users cannot query tables of this datasource)",
    switchSuccess: "Table ACL switch updated",
    saveSuccess: "Grants saved (effective immediately)",
    deleteSuccess: "Table grants of this subject cleared",
    fullAccess: "Full access",
    clearGrant: "Clear grants",
    columns: {
      subject: "Subject",
      scope: "Granted tables"
    },
    labels: {},
    placeholders: {
      subject: "Select a subject",
      tables: "Select tables (multiple)"
    },
    groups: {
      role: "Roles",
      user: "Users",
      organization: "Organizations"
    }
  }
},
  featureRules: {
  title: "Feature Rules",
  columns: {
    code: "Rule Code",
    data_object: "Data Object",
    data_layer: "Data Layer",
    target_level: "Target Level",
    feature_name: "Feature Name",
    enabled: "Enabled",
    priority: "Priority",
    policy_description: "Policy Description",
    version: "Version",
    thresholds: "Thresholds",
    created_time: "Created At",
    updated_time: "Updated At",
    actions: "Actions"
  },
  actions: {
    create: "Create",
    edit: "Edit",
    delete: "Delete",
    toggle: "Enable/Disable",
    aiAssist: "AI Assist",
    refresh: "Refresh"
  },
  form: {
    code: "Rule Code",
    codePlaceholder: "e.g. SUPPLIER_OTD_RULE",
    data_object: "Data Object",
    data_layer: "Data Layer",
    target_level: "Target Level",
    feature_name: "Feature Name",
    enabled: "Enabled",
    priority: "Priority",
    policy_description: "Policy Description",
    policyDescriptionPlaceholder: "Natural language description of the rule's business meaning",
    thresholds: "Threshold Config",
    addThreshold: "Add Threshold",
    version: "Version (Optimistic Lock)"
  },
  messages: {
    created: "Rule created",
    updated: "Rule updated",
    deleted: "Rule deleted",
    toggled: "Status toggled",
    failed: "Operation failed"
  },
  errors: {
    versionConflict: "Version conflict, please refresh and retry",
    referencing: "Rule is referenced and cannot be deleted",
    llmUnavailable: "AI assist is unavailable"
  }
},
  enums: {
  metricType: {
    MEASURE: "Measure",
    RATIO: "Ratio",
    DIFFERENCE: "Difference",
    DERIVED: "Derived"
  },
  metricAggregationOrder: {
    WEIGHTED_RATIO: "Weighted ratio (SUM(num)/SUM(den))",
    AVG_OF_RATIOS: "Average of ratios (AVG(num/den))",
    NONE: "None"
  },
  metricExecutionSource: {
    COMPILED: "Compiled from structure",
    ESCAPE_HATCH: "Hand-written formula",
    NONE: "No executable form"
  },
  metricStatus: {
    DRAFT: "Draft",
    PUBLISHED: "Published"
  },
  timeGrain: {
    day: "Day",
    week: "Week",
    month: "Month",
    quarter: "Quarter",
    year: "Year"
  },
  kpiStatus: {
    DRAFT: "Draft",
    PUBLISHED: "Published",
    DEPRECATED: "Deprecated"
  },
  featureStatus: {
    DRAFT: "Draft",
    ACTIVE: "Active",
    DEPRECATED: "Deprecated"
  },
  featureRefreshFrequency: {
    DAILY: "Daily",
    WEEKLY: "Weekly",
    MONTHLY: "Monthly"
  },
  datasourceType: {
    oracle: "Oracle",
    postgresql: "PostgreSQL",
    mysql: "MySQL"
  },
  oracleVersion: {
    modern: "12c and above (FETCH FIRST)",
    legacy: "11g and below (ROWNUM)"
  },
  modelCapability: {
    chat: "Chat",
    embedding: "Embedding",
    rerank: "Rerank",
    vision: "Vision"
  },
  provider: {
    openai: "OpenAI",
    azure_openai: "Azure OpenAI",
    moonshot: "Moonshot (Kimi)",
    openai_compatible_proxy: "Compatible Proxy (DeepSeek/Qwen)",
    ollama: "Local Ollama"
  },
  dataType: {
    STRING: "String STRING",
    INT: "Integer INT",
    DECIMAL: "Decimal DECIMAL",
    DATETIME: "Date DATETIME",
    BOOLEAN: "Boolean BOOLEAN"
  },
  aggFunction: {
    SUM: "Sum SUM",
    AVG: "Average AVG",
    COUNT: "Count COUNT",
    MAX: "Max MAX",
    MIN: "Min MIN"
  },
  objectType: {
    Master: "Master Data Master",
    Transaction: "Transaction Document Transaction",
    Reference: "Reference/Config Reference",
    Event: "Event Event"
  },
  semanticRelationType: {
    SUPPLIES: "Supplies SUPPLIES",
    CONTAINS: "Contains CONTAINS",
    GENERATES: "Generates GENERATES",
    INSPECTED_BY: "Inspected By INSPECTED_BY",
    GENERATED: "Generated GENERATED",
    RELATED_TO: "Related To RELATED_TO"
  },
  entityType: {
    class: "Class",
    property: "Property",
    metric: "Metric"
  },
  agentTriggerType: {
    user_question: "User Question",
    scheduled: "Scheduled",
    event: "Event"
  },
  agentResponseLatency: {
    realtime: "Realtime",
    batch: "Batch"
  },
  agentStatus: {
    active: "Active",
    draft: "Draft",
    deprecated: "Deprecated"
  },
  agentPermission: {
    read: "Read",
    masked_read: "Masked Read",
    forbidden: "Forbidden",
    forbidden_write: "Forbidden Write"
  }
},
  audit: {
  filters: {
    entityType: "Entity Type",
    allEntityTypes: "All",
    entityId: "Entity ID",
    actor: "Actor",
    actorDepartments: "Department",
    action: "Action",
    since: "Since",
    until: "Until"
  },
  columns: {
    id: "ID",
    entityType: "Entity Type",
    entityId: "Entity ID",
    action: "Action",
    actor: "Actor",
    actorDepartments: "Dept.",
    createdAt: "Timestamp",
    beforeJson: "Before",
    afterJson: "After"
  },
  expandChanges: "Changes",
  noChanges: "No change data",
  total: "{total} records",
  export: {
    button: "Export",
    csv: "Export CSV",
    json: "Export JSON Lines",
    loading: "Exporting..."
  }
},
  wikiImport: {
  title: "Knowledge Import",
  steps: {
    source: "Paste Source",
    model: "Select Model",
    preview: "Preview Drafts",
    confirm: "Result"
  },
  uploadButton: "Upload file",
  uploadButtonUploading: "Parsing…",
  uploadProgress: "Parsing file (PDF scans will run OCR, please wait)…",
  uploadHint: "Supports PDF / Word (.docx) / PPT (.pptx) / Excel (.xlsx/.xls) / Markdown / plain text. The extracted text fills the box below so you can check it before splitting.",
  sourceLabel: "Raw content (Markdown; split by the shallowest heading level)",
  sourcePlaceholder: "Paste the knowledge source here, e.g.:\n\n## Supplier Admission Rules\n\nRegistered capital >= 10M.\n\n## Supplier Tiering Rules\n\nA/B/C by annual spend.",
  sourceTypeLabel: "Source type",
  sourceRefLabel: "Source reference",
  sourceRefPlaceholder: "File name, document id, or link — for traceability",
  autoClassifyLabel: "Auto-classify",
  autoClassifyHint: "When on, each entry is classified by the model (adjustable later)",
  useTwoStepLabel: "Deep Analysis Mode",
  useTwoStepHint: "When on, analyzes entities/concepts/ontology links first (higher quality, double cost)",
  modelLabel: "Processing model",
  modelPlaceholder: "Pick an available model",
  noModels: "No model available — add one under Model Config first",
  modelUnusable: "unusable",
  fallbackModelLabel: "Fallback model (optional)",
  fallbackModelPlaceholder: "Used automatically when the primary call fails",
  previewSummary: "{count} draft(s) parsed (limit {max}). Edit titles and content before importing.",
  draftIndex: "Draft {index}",
  columns: {
    title: "Title",
    content: "Content",
    status: "Status",
    total: "Total",
    success: "Succeeded",
    skipped: "Skipped",
    failed: "Failed",
    errorMessage: "Notes",
    actions: "Actions"
  },
  actions: {
    removeDraft: "Remove",
    repreview: "Re-split",
    execute: "Import",
    importAnother: "Import another batch",
    reloadModels: "Reload",
    retry: "Retry",
    retryTooltip: "Re-run with the same drafts — unchanged entries are skipped automatically"
  },
  resultMessage: "Import task finished with status: {status}",
  resultCounts: "{total} total, {success} succeeded, {skipped} skipped, {failed} failed, cost ${cost}",
  tasksTitle: "Recent import tasks",
  noTasks: "No import tasks yet",
  errors: {
    previewFailed: "Failed to split the source — please check the content",
    parseFileFailed: "Could not parse the file. Use PDF / Word (.docx) / PPT (.pptx) / Excel (.xlsx/.xls) / Markdown / plain text; legacy .doc/.ppt must be re-saved as .docx/.pptx.",
    fileTooLarge: "The file is too large (10 MB per upload). Split or compress it and retry.",
    modelUnusable: "The selected model is unavailable. Pick another one (add credentials under Model Config).",
    modelsLoadFailed: "Failed to load the model list. You cannot continue while the model dropdown is empty.",
    tooManyDrafts: "This source splits into {count} entries, over the {max}-per-import limit. Remove some drafts first, or import in batches."
  }
},
  wikiPages: {
  title: "Knowledge Pages",
  empty: "No knowledge pages yet — create one, or bulk-import under Knowledge Import",
  undetermined: "Undetermined",
  filters: {
    search: "Search title / content",
    dimension: "Filter by dimension",
    status: "Filter by status"
  },
  search: {
    semantic: "Semantic",
    keyword: "Keyword",
    score: "Score",
    snippet: "Matched snippet",
    noHits: "No semantically matched knowledge pages",
    fallbackNotice: "Vector search unavailable — fell back to keyword search"
  },
  columns: {
    title: "Title",
    dimension: "Dimension",
    status: "Status",
    structureStage: "Structure",
    version: "Version",
    pageId: "Page ID",
    createdAt: "Created At"
  },
  dimensions: {
    OBJECT: "Business Object",
    RULE: "Business Rule",
    PROCESS: "Business Process",
    CONCEPT: "Business Definition",
    METRIC: "Business Metric",
    POLICY: "Policy",
    DOCUMENT: "Document",
    FAQ: "FAQ"
  },
  statuses: {
    DRAFT: "Draft",
    REVIEW: "In review",
    APPROVED: "Approved",
    EFFECTIVE: "Effective",
    EXPIRED: "Expired"
  },
  actions: {
    create: "New page",
    saveDimension: "Confirm classification",
    rejectDimension: "Reject classification"
  },
  deleteConfirm: "Delete \"{title}\"? Its claims, relations and artifacts are deleted with it.",
  batchDelete: {
    action: "Delete selected",
    title: "Delete knowledge pages",
    count: "This will delete {count} knowledge page(s).",
    cascadeHint: "Claims, evidence, knowledge relations, structure suggestions and executable rules attached to each page are deleted with it. Relations from other pages that point here become dangling references — resolve them under Conflict Detection.",
    confirm: "Delete",
    selected: "{count} selected",
    idSeparator: ", ",
    result: "Deleted {deleted} page(s); cleaned up {claims} claim(s), {relations} relation(s), {suggestions} suggestion(s), {rules} rule(s), {workflows} workflow(s).",
    partialNotFound: "{count} page(s) were not deleted (not found or already deleted): {ids}"
  },
  form: {
    content: "Content (Markdown)",
    dimension: "Dimension",
    authorityLevel: "Authority Level",
    authorityLevelPlaceholder: "Select L0–L5"
  },
  detail: {
    meta: "Page {pageId} | v{version} | stage {stage}",
    dimension: "Dimension",
    noSuggestion: "No auto-classification for this page (classification was off at import, or the model returned nothing).",
    suggestion: "Model suggests: {dimension} (confidence {confidence})",
    rejectHint: "Rejecting means this knowledge belongs to no dimension. It is recorded as learning feedback to correct the classifier.",
    statusTitle: "Lifecycle status",
    content: "Content",
    authorityLevel: "Authority Level",
    saveSuccess: "Saved successfully",
    tabs: {
      basic: "Basic Info",
      claims: "Claims",
      relations: "Relations",
      conflicts: "Conflicts"
    },
    transitions: {
      toReview: "Submit for review",
      toApproved: "Approve",
      toEffective: "Activate",
      toExpired: "Expire",
      backToDraft: "Back to draft",
      backToReview: "Back to review"
    },
    noMoreTransitions: "No further transitions available",
    statusHint: "Switch freely among all states (DRAFT / REVIEW / APPROVED / EFFECTIVE / EXPIRED). The change time is recorded automatically.",
    confirm: "Confirm changing status from \"{from}\" to \"{to}\"?",
    confirmIrreversible: "Confirm changing status from \"{from}\" to \"{to}\"? Once expired, the entry no longer takes effect but the row is retained for audit.",
    ok: "Confirm",
    cancel: "Cancel",
    currentStatus: "Current: {status}"
  },
  errors: {
    titleRequired: "Title is required",
    contentRequired: "Content is required",
    reclassifyFailed: "Failed to record the classification. Please retry.",
    deleteFailed: "Delete failed. Please retry.",
    batchDeleteFailed: "Bulk delete failed. Please retry.",
    statusUpdateFailed: "Status update failed. Please retry."
  },
  claims: {
    empty: "No claims yet",
    claimText: "Claim",
    claimType: "Type",
    evidenceCount: "Evidence",
    sourceType: "Source Type",
    sourceId: "Source ID",
    section: "Section",
    paragraph: "Paragraph",
    content: "Content",
    noEvidence: "No evidence",
    evidences: "evidence(s)",
    reExtract: "Re-extract",
    forceReExtractTitle: "Force re-extract?",
    forceReExtractDesc: "This will delete the current {count} claim(s) and their evidence, then re-extract with the selected model.",
    forceReExtractOk: "Delete & re-extract",
    extractDone: "Extracted {count} claim(s)",
    extractAlreadyDone: "Claims already extracted for this page",
    extractFailed: "Extraction failed ({status}), please retry",
    extractStatus: "Extraction status: {status}",
    confidence: "Confidence",
    confidenceShort: {
      HIGH: "High",
      MEDIUM: "Medium",
      LOW: "Low",
      REFUSE: "Refuse"
    },
    confidenceLevels: {
      HIGH: "High confidence, suitable as decision basis",
      MEDIUM: "Medium confidence, review recommended",
      LOW: "Low confidence, for reference only"
    },
    refuseTooltip: "Cannot determine, reason: {reason}",
    authorityDepartment: "Authority Department",
    authorityLevel: "Authority Level"
  },
  relations: {
    empty: "No relations yet",
    pending: "Pending",
    confirmed: "Confirmed",
    discover: "Discover",
    discoverTitle: "Discover candidate relations",
    confirm: "Confirm",
    reject: "Reject",
    confirmSuccess: "Relation confirmed",
    rejectSuccess: "Relation rejected",
    discovered: "Discovered {count} candidate relation(s)",
    relationType: "Relation Type",
    downstreamType: "Downstream Type",
    downstreamId: "Downstream ID",
    confidence: "Confidence"
  },
  conflicts: {
    detect: "Detect conflicts",
    noneFound: "No conflicts detected",
    found: "Found {count} conflict(s)",
    resolve: "Resolve",
    resolved: "Conflict resolved",
    type: "Type",
    severity: "Severity",
    description: "Description",
    actions: "Actions"
  }
},
  wikiConflicts: {
  title: "Conflict Detection",
  empty: "No conflicts match the filters",
  idSeparator: ", ",
  filters: {
    status: "Filter by status",
    severity: "Filter by severity",
    type: "Filter by type"
  },
  columns: {
    type: "Type",
    severity: "Severity",
    pageIds: "Pages",
    description: "Description",
    detectedBy: "Detected by"
  },
  types: {
    CONTRADICTION: "Contradiction",
    STALENESS: "Staleness",
    GAP: "Gap",
    OVERLAP: "Overlap"
  },
  severities: {
    CRITICAL: "Critical",
    HIGH: "High",
    MEDIUM: "Medium",
    LOW: "Low"
  },
  statuses: {
    OPEN: "Open",
    RESOLVED: "Resolved"
  },
  detectors: {
    RULE: "Rule",
    LLM: "Model"
  },
  actions: {
    resolve: "Resolve",
    RESOLVED: "Fixed",
    MERGED: "Merged",
    IGNORED: "False positive"
  },
  resolvePlaceholder: "Choose an outcome",
  resolveHint: "Only “false positive” means the detector was wrong. It feeds mechanism 3's accuracy stats, so do not pick it casually.",
  errors: {
    alreadyResolved: "This conflict was already resolved (terminal state). The list has been refreshed.",
    resolveFailed: "Resolve failed. Please retry."
  }
},
  wikiSuggestions: {
  title: "Structure Suggestions",
  empty: "No suggestions match the filters",
  orphan: "(page no longer exists: {pageId})",
  confirmAccept: "Accepting materializes an executable rule / process draft and cannot be undone. Accept?",
  confirmReject: "Rejecting moves this suggestion to a terminal state. Reject?",
  filters: {
    status: "Filter by status"
  },
  columns: {
    pageTitle: "Knowledge page",
    dimension: "Suggested dimension",
    structure: "Extracted structure",
    confidence: "Confidence",
    status: "Status"
  },
  statuses: {
    PENDING: "Pending",
    ACCEPTED: "Accepted",
    REJECTED: "Rejected"
  },
  actions: {
    generate: "Generate",
    accept: "Accept",
    reject: "Reject"
  },
  generatePageLabel: "Knowledge page",
  generatePagePlaceholder: "Search by title",
  generateModelLabel: "Extraction model (optional)",
  generateModelPlaceholder: "Leave empty for deterministic pre-screening only",
  generateHint: "Works without a model: deterministic pre-screening first tells you which kind of structured knowledge this looks like, and you decide whether to spend a model call.",
  generated: "Generated {count} suggestion(s) ({kind})",
  generatedNone: "No new suggestions generated",
  errors: {
    generateFailed: "Failed to generate suggestions. Please retry.",
    alreadyResolved: "This suggestion was already resolved (terminal state). The list has been refreshed.",
    resolveFailed: "Resolve failed. Please retry."
  }
},
  wikiChat: {
  title: "Wiki Chat",
  suggestionsTitle: "Try asking:",
  send: "Send",
  inputPlaceholder: "Ask a question — answers are synthesized from Enterprise Wiki semantic retrieval...",
  noHits: "No relevant knowledge found in the Enterprise Wiki."
},
  wikiGraph: {
  title: "Knowledge Graph",
  recompute: "Recompute Communities",
  recomputeDone: "Detected {communities} communities covering {pages} pages",
  includeIsolated: "Show isolated pages",
  truncatedHint: "Graph exceeds size limit — showing top 500 nodes by connection count",
  empty: "No knowledge relations yet — confirm some relation candidates on the Wiki Pages page first",
  communities: "Communities",
  noCommunities: "No communities detected yet — click \"Recompute Communities\"",
  communityMeta: "{pages} pages · cohesion {cohesion}",
  edgeTooltip: "Relevance score: {score}",
  insights: {
    title: "Graph Insights",
    rescan: "Rescan Insights",
    rescanning: "Scanning…",
    rescanDone: "Scan done — surprising {surprising} · gaps {gaps} · bridges {bridges} ({failures} explanation failures)",
    never: "Never scanned — click \"Rescan Insights\" to analyze the knowledge network",
    tabSurprising: "Surprising Connections",
    tabGaps: "Knowledge Gaps",
    tabBridges: "Bridge Nodes",
    noExplanation: "(No LLM explanation yet)",
    gapIsolated: "Isolated",
    gapMissingDimension: "Missing Dimension",
    gapSparse: "Sparse Community",
    surprisingSource: "{comm} · {dim}",
    actionReclassify: "Reclassify",
    actionFindRelations: "Find Relations",
    actionSuggestTopic: "Suggest Topic",
    previewTitleClassify: "Suggested Dimension",
    previewTitleRelations: "Candidate Relations",
    previewTitleTopic: "Suggested Topic",
    primarySuggestion: "Model suggests: {primary}",
    confidence: "Confidence: {value}",
    alternatives: "Alternatives: {list}",
    basedOnTitles: "Based on {count} page titles:",
    noSuggestion: "Model gave no suggestion",
    confirm: "Confirm",
    cancel: "Cancel",
    successReclassify: "Dimension written: {dimension}",
    successRelations: "{count} candidate relation(s) written",
    successTopic: "Community topic written: {topic}",
    emptyCandidates: "No candidates to confirm"
  }
},
  wikiCoverage: {
  title: "Coverage Dashboard",
  unassigned: "No domain",
  gapsTitle: "Knowledge gaps",
  noGaps: "No gaps — every domain-tagged class has usable knowledge",
  mappingsTitle: "Business domain tags",
  noMappings: "No ontology class has been tagged with a domain yet",
  unlinkedTitle: "{count} page(s) are not linked to any confirmed business object",
  unlinkedHint: "These pages are invisible in the coverage matrix (every cell is tied to a class), and Agents cannot find them when searching by business object either. Link them or fix their dimension.",
  pageCounts: "{total} total / {approved} approved",
  confirmRemove: "Removing this tag sends the related cells back to “no domain”. Continue?",
  classPlaceholder: "Search ontology class",
  domainPlaceholder: "Type or pick a domain",
  domainHint: "A domain is a classification axis, not a fixed vocabulary: when knowledge reaches a new area, just type the new domain.",
  refreshDone: "Refreshed: {cells} cells covering {mapped}/{classes} domain-tagged classes, {removed} stale cell(s) removed.",
  actions: {
    refresh: "Refresh coverage",
    addMapping: "Tag domain"
  },
  summary: {
    totalCells: "Matrix cells",
    missing: "Fully missing",
    complete: "Covered cells",
    unassigned: "Untagged cells"
  },
  statuses: {
    COMPLETE: "Covered",
    PARTIAL: "Partial",
    OUTDATED: "Outdated",
    MISSING: "Missing"
  },
  columns: {
    dimension: "Dimension",
    className: "Ontology class",
    domain: "Domain",
    status: "Coverage",
    pages: "Pages"
  },
  errors: {
    refreshFailed: "Refresh failed. Please retry.",
    removeFailed: "Remove failed. Please retry.",
    mappingGone: "That tag is already gone (someone may have just removed it). The list has been refreshed."
  }
},
  wikiLinks: {
  title: "Wiki ↔ Ontology Link Management",
  tabs: {
    class: "Class",
    property: "Property",
    metric: "Metric"
  },
  addBinding: "Add Binding",
  scopePage: "Entire page",
  scopeChunk: "This chunk only",
  scopeLabel: "Scope",
  chunkIdLabel: "Chunk ID",
  chunkIdPlaceholder: "Enter chunk_id",
  chunkIdRequired: "Please enter chunk ID",
  ontologyObject: "Ontology object",
  ontologyPlaceholder: "Search or select ontology object",
  ontologyRequired: "Please select an ontology object",
  weight: "Weight",
  note: "Note",
  revoke: "Revoke",
  submit: "Submit",
  cancel: "Cancel",
  addSuccess: "Added successfully",
  addFailed: "Add failed",
  revokeSuccess: "Revoked",
  revokeFailed: "Revoke failed",
  loadFailed: "Failed to load links",
  loadTargetsFailed: "Failed to load linkable targets",
  noLinks: "No links",
  selectPageHint: "Select a Wiki page on the left first",
  pageTreeLabel: "Select Wiki page",
  treeLoadFailed: "Failed to load category tree",
  edit: "Edit",
  editBinding: "Edit Binding",
  updateSuccess: "Updated",
  updateFailed: "Update failed",
  pageSearchPlaceholder: "Search all pages (title/content)",
  treeLimitHint: "Showing {shown}/{total} pages; use the search above to reach the rest",
  searchResultCount: "Matches: {total}",
  searchFailed: "Page search failed",
  noSearchResults: "No matching pages",
  uncategorized: "Uncategorized"
},
  wikiCategories: {
  title: "Wiki Category Management",
  description: "Manage the category tree for Wiki pages. A newly created category can have a wiki_page attached as its overview page.",
  columns: {
    name: "Name",
    parent: "Parent Category",
    sortOrder: "Sort Order",
    page: "Overview Page",
    description: "Description"
  },
  actions: {
    create: "New Category",
    edit: "Edit",
    delete: "Delete",
    refresh: "Refresh"
  },
  form: {
    name: "Category Name",
    namePlaceholder: "e.g. Procurement Management",
    parent: "Parent Category",
    parentPlaceholder: "Top level (leave unselected)",
    sortOrder: "Sibling order (lower number comes first)",
    description: "Description",
    pageId: "Overview Page (optional)",
    pageIdPlaceholder: "Select a wiki_page as the overview"
  },
  messages: {
    created: "Category created",
    updated: "Category updated",
    deleted: "Category deleted",
    createFailed: "Create failed (possibly a name conflict or the parent category was deleted)",
    updateFailed: "Update failed (this may form a cycle: a category cannot be attached to its own descendant)",
    deleteFailed: "Delete failed",
    confirmDelete: "Delete category \"{name}\"? Its subcategories will be promoted to top level."
  },
  empty: "No categories yet — click \"New Category\" in the top right to start."
},
  agentTools: {
  title: "Tool Configuration",
  columns: {
    name: "Name",
    description: "Description",
    dataObject: "Data Object",
    dataLayers: "Data Layers",
    handlerKind: "Handler Kind",
    handlerRef: "Handler Ref",
    enabled: "Enabled",
    updatedTime: "Updated"
  },
  actions: {
    create: "Create",
    edit: "Edit",
    delete: "Delete",
    toggle: "Toggle",
    refresh: "Refresh"
  },
  form: {
    name: "Name (immutable after creation)",
    description: "Description (max 2000 chars)",
    dataObject: "Data Object (auto-uppercased on save)",
    dataLayers: "Data Layers (multi-select)",
    inputSchema: "Input Schema (JSON)",
    handlerKind: "Handler Kind",
    handlerRef: "Handler Ref",
    argExtractorKind: "Arg Extractor"
  },
  messages: {
    created: "Created",
    updated: "Updated",
    deleted: "Deleted",
    toggled: "Toggled",
    failed: "Operation failed"
  },
  errors: {
    versionConflict: "Version conflict, please refresh and retry",
    inUseByAgent: "Tool is referenced by Agent(s) {agentCodes}, cannot delete",
    nameImmutable: "Tool name cannot be changed after creation"
  }
},
  systemConfig: {
  title: "System Config",
  columns: {
    key: "Key",
    value: "Value",
    description: "Description",
    updatedTime: "Updated",
    actions: "Actions"
  },
  actions: {
    edit: "Edit",
    refresh: "Refresh",
    save: "Save",
    cancel: "Cancel"
  },
  modal: {
    editTitle: "Edit System Config",
    keyReadonlyHelp: "key is immutable; add new keys via alembic + seed",
    valuePlaceholder: "Empty / boolean string / JSON-like text supported"
  },
  messages: {
    updated: "Updated"
  },
  errors: {
    loadFailed: "Load failed",
    updateFailed: "Update failed",
    valueTooLong: "value must be <= 4096 chars"
  },
  empty: "empty"
},
  dataQualityGenerate: {
  title: "Rule Generation Wizard",
  stepClass: "Select Ontology Class",
  stepDatasource: "Select Data Source",
  stepPreview: "Preview Rules",
  stepConfirm: "Confirm & Create",
  className: "Ontology Class",
  datasource: "Data Source",
  mappingStatus: "Mapping Status",
  suggestions: "Suggested Rules",
  blocked: "Not Generated (Blocked)",
  llmPanel: "AI Suggestions (from property descriptions)",
  llmModelSelect: "Model",
  llmModelSelectPlaceholder: "Select an LLM model",
  llmModelsLoadFailed: "Failed to load model list, please retry",
  adopt: "Adopt & Persist",
  adopted: "Adopted",
  adoptedHint: "Persisted to ontology property",
  confirmBtn: "Confirm & Create",
  created: "Created",
  skipped: "Skipped",
  noProperties: "This class has no properties. Please maintain the ontology first.",
  previewEmpty: "Please complete the previous steps first.",
  confirmSuccess: "Rule generation complete",
  columns: {
    select: "Select",
    ruleCode: "Rule Code",
    ruleType: "Rule Type",
    targetColumn: "Target Column",
    threshold: "Threshold",
    severity: "Severity",
    status: "Status",
    reason: "Reason",
    propertyName: "Property Name"
  },
  selectClassPlaceholder: "Select an ontology class",
  selectDatasourcePlaceholder: "Select a data source",
  selectAll: "Select all new",
  deselectAll: "Deselect all",
  noSuggestions: "No AI suggestions available",
  suggestedValues: "Suggested Values",
  confidence: "Confidence",
  rationale: "Rationale",
  skippedList: "Skipped Codes",
  startOver: "Start Over",
  messages: {
    loadClassesFailed: "Failed to load ontology classes",
    loadDatasourcesFailed: "Failed to load data sources",
    previewFailed: "Failed to preview rules",
    confirmFailed: "Failed to create rules",
    confirmNothingSelected: "Select at least one rule with status NEW (existing rules are already saved)",
    parseFailed: "AI parsing failed",
    applyFailed: "Failed to apply suggestion",
    applied: "Suggestion applied",
    adoptNotApplicable: "not_null and other non-value-list constraints have no auto-apply path yet. Please contact the administrator to extend ontology_property fields, or configure it manually on the ontology page.",
    alreadyAdopted: "This property has already been adopted"
  }
},
  ontologyPropertyAdmin: {
  title: "Ontology Property Management",
  subtitle: "View and edit LLM-adopted allowed_values across all ontology classes in one place.",
  filter: {
    all: "All classes",
    keywordPlaceholder: "Search property name / alias / column / description (case-insensitive)"
  },
  values: {
    none: "Unconstrained"
  },
  columns: {
    className: "Class",
    propertyName: "Property",
    dataType: "Data Type",
    allowedValues: "Allowed Values",
    actions: "Actions"
  },
  modal: {
    editTitle: "Edit Property: {name}"
  },
  form: {
    description: "Description",
    descriptionHint: "Text the LLM reads when inferring constraints",
    descriptionPlaceholder: "e.g. Business status code; see allowed values below",
    allowedValues: "Allowed Values",
    allowedValuesHint: "Manually adjust LLM-adopted values; [] = clear, null = no change",
    allowedValuesPlaceholder: "Type a value and press Enter or comma to add",
    allowedValuesHelp1: "• Values must not contain single quotes (SQL injection guard)",
    allowedValuesHelp2: "• Consistent with apply-suggestion: null = no change, [] = clear",
    isNotNull: "Not Null (is_not_null)",
    isNotNullHint: "Toggle on to mark this column as required; rule engine derives COMPLETENESS rules",
    minValue: "Min (min_value)",
    minValueHint: "Range lower bound; pairs with max_value. For non-numeric (dates, lexicographic), use the backend API instead.",
    minValuePlaceholder: "e.g. 0",
    maxValue: "Max (max_value)",
    maxValueHint: "Range upper bound; pairs with min_value",
    maxValuePlaceholder: "e.g. 100",
    regexPattern: "Regex (regex_pattern)",
    regexPatternHint: "Regular expression; rule engine derives PATTERN rules; must compile",
    regexPatternPlaceholder: "e.g. ^[A-Z]{2}-\\d+$"
  },
  messages: {
    loadFailed: "Failed to load ontology properties",
    updated: "Saved",
    updateFailed: "Save failed",
    badValue: "Invalid value (contains single quote or is empty)"
  }
},
  businessObject: {
  title: "Business Objects",
  newButton: "New Business Object",
  view: {
    list: "List",
    card: "Cards",
  },
  card: {
    pendingBinding: "Pending binding",
    noDescription: "No description",
    editAction: "Edit business object",
    deleteAction: "Delete business object",
    openDetail: "View details of business object {code}",
  },
  columns: {
    code: "Code",
    name: "Name",
    headerClassId: "Header Class",
    primaryDomain: "Primary Domain",
    attachedDomains: "Attached Domains",
    graphLabel: "Graph Label",
    description: "Description",
    updatedTime: "Updated Time"
  },
  filters: {
    code: "Code",
    name: "Name"
  },
  modal: {
    createTitle: "New Business Object",
    editTitle: "Edit Business Object",
    confirmDelete: "Delete business object \"{code}\"?"
  },
  messages: {
    loadFailed: "Failed to load business objects",
    createSuccess: "Created",
    updateSuccess: "Updated",
    deleteSuccess: "Deleted",
    deleteFailed: "Delete failed: {detail}",
    submitFailed: "Submit failed: {detail}"
  },
  tooltips: {
    headerClassId: "Link to an ontology class; graph label is auto-derived from its className",
    primaryDomain: "A business object has exactly one primary data domain; ontology classes inherit it via the header class",
    attachedDomains: "Attached domains (multiple allowed, cannot duplicate the primary); both take effect for Agent domain authorization",
    graphLabelAuto: "Auto-derived from the header class; switching the header class updates it"
  },
  placeholders: {
    selectHeaderClass: "Search by class name or alias",
    selectPrimaryDomain: "Select primary data domain",
    selectAttachedDomains: "Select attached data domains (multiple)",
    noDomain: "No enabled data domains",
    graphLabelAuto: "(auto-filled after picking a header class)",
    noClass: "No ontology classes available",
    codeNew: "e.g. INVOICE (uppercase letters, digits, underscore; 1-20 chars)"
  },
  validation: {
    codeFormat: "Code must be uppercase letters, digits, or underscore; 1-20 chars",
    attachedEqualsPrimary: "Attached domains cannot duplicate the primary domain"
  }
},
  objectWorkbench: {
    title: "Object Workbench",
    list: {
      title: "Object Workbench",
      searchPlaceholder: "Search objects (name / code)",
      total: "{count} objects",
      empty: "No matching objects",
      loadFailed: "Failed to load object workbench: {detail}",
      enter: "Open workbench",
      newModeling: "New object & model it",
    },
    loading: "Loading object workbench…",
    empty: "No object workbench data",
    loadFailed: "Failed to load object workbench: {detail}",
    back: "Back to list",
    openWizard: "Modeling wizard",
    unbound: "Pending binding (no header class)",
    metric: {
      name: "Metric",
      agg: "Aggregation",
      attached: "Attached",
      action: "Action",
      yes: "Attached",
      no: "Not attached",
      attach: "Attach to this object",
      detach: "Detach",
      refresh: "Refresh metrics",
      attachedTip: "Attached to this business object",
      detachedTip: "Detached",
      hint: "Attach an existing metric to this business object (metrics are still maintained in /ontology)",
    },
    manage: {
      openClass: "Manage ontology classes",
      openProperty: "Manage properties",
      openRelation: "Manage relations (Join / semantic)",
      openMetric: "Manage metrics",
    },
    nav: {
      label: "Object workbench section navigation",
      siblings: "Objects in the same domain",
      sameDomain: "Same domain",
      related: "Related"
    },
    sections: {
      definition: "Object definition",
      data: "Data & knowledge",
      capability: "Business capability",
      governance: "Access governance",
      version: "Version & runtime"
    },
    role: {
      HEADER: "Header",
      RELATED: "Related"
    },
    sidebar: {
      label: "Object field sidebar",
      searchLabel: "Search fields",
      searchPlaceholder: "Search business name / technical name / source",
      empty: "No matching field",
      itemLabel: "Field {name} (technical name {technical})",
      editFirst: "Edit the first field"
    },
    field: {
      action: "Action",
      filteredByClass: "Only fields of {className}",
      businessName: "Business name",
      technicalName: "Technical name",
      className: "Class",
      role: "Role",
      source: "Source",
      sourceColumn: "Source column",
      owner: "Owner",
      owner2: "Owner department",
      dataType: "Data type",
      unit: "Unit",
      allowedValues: "Allowed values",
      nullable: "Nullable",
      description: "Description",
      keyFlags: "Key flags",
      primaryKey: "Primary key",
      foreignKey: "Foreign key",
      shared: "Shared",
      sharedTag: "Shared",
      sharedHint: "The class is shared by several business objects; without version isolation it cannot be rewritten here",
      yes: "Yes",
      no: "No",
      openLabel: "Open maintenance drawer for field {name}"
    },
    drawer: {
      title: "Field maintenance: {name}",
      titleEmpty: "Field maintenance",
      unsavedTitle: "Unsaved changes",
      unsavedContent: "Closing discards the unsaved changes. Close anyway?",
      discard: "Discard and close",
      keepEditing: "Keep editing",
      serverValueLabel: "Current server value: ",
      reloadServerValue: "Load server value",
      readOnlyTitle: "Read-only field",
      sharedDescription: "This field is shared by: {objects}. Maintain it in the original entry (ontology management).",
      readOnlyDescription: "The current identity has no maintenance permission; maintain it in the original entry."
    },
    messages: {
      saved: "Field saved",
      conflict: "The field was changed by someone else; review the current server value before submitting (your input is kept)",
      sharedBlocked: "The field is shared by the following objects and lacks version isolation, direct rewrite is blocked: {objects}",
      saveFailed: "Save failed: {detail}"
    },
    relation: {
      source: "Source class",
      target: "Target class",
      type: "Relation type",
      executable: "Executable join",
      yes: "Executable",
      no: "Unverified",
      unverifiedHint: "An unverified business relation never produces an executable join and never generates SQL"
    },
    governance: {
      canEdit: "Can edit fields",
      canQuery: "Can query instances",
      canPublish: "Can publish",
      reasons: "Restrictions",
      openOntology: "Open ontology management (original entry)",
      openPropertyAdmin: "Open ontology property admin (original entry)"
    },
    version: {
      revision: "Object revision",
      updatedTime: "Updated time",
      classVersion: "Header class version",
      queryInstances: "Query instances",
      publish: "Publish"
    },
    wizard: {
      title: "Modeling wizard",
      stepDuplicate: "Duplicate check",
      stepDomain: "Confirm domain",
      stepBind: "Binding",
      stepFields: "Fields & sources",
      stepValidate: "Validate",
      stepSubmit: "Submit for review",
      code: "Object code",
      codePlaceholder: "e.g. INVOICE (uppercase letters / digits / underscore, 1-20 chars)",
      name: "Object name",
      primaryDomain: "Primary domain",
      bindMode: "Binding mode",
      bindNew: "Create a new ontology class",
      bindExisting: "Bind an existing ontology class",
      className: "Ontology class name",
      bindPlaceholder: "Select an ontology class",
      addField: "Add field",
      fieldName: "Technical name",
      fieldAlias: "Business name",
      fieldType: "Data type",
      fieldSource: "Source column",
      fieldUnit: "Unit",
      duplicateWarning: "Duplicate warning: the following names are already taken",
      useSuggested: "Use suggested code {code}",
      validateOk: "Validation passed; ready to submit for review",
      validateFailed: "Validation failed",
      issueCodeFormat: "The object code must be uppercase letters / digits / underscore, 1-20 chars",
      issueName: "The object name is required",
      issueDomain: "A primary domain must be selected",
      issueClassName: "The ontology class name is required when creating a new class",
      issueBind: "An ontology class must be selected when binding an existing one",
      issueFieldName: "Every field needs a name (technical identifier)",
      issueFields: "At least one field is required",
      existingFields: "Existing fields of the bound class (not recreated; add new ones below)",
      issueDuplicateField: "Field technical names must be unique",
      created: "Modeling submitted",
      submitHint: "Submitting reuses the existing controlled maintenance capability; review and publishing stay in the original ontology entry",
      submit: "Submit modeling",
      next: "Next",
      previous: "Previous",
      checkFailed: "Duplicate check failed: {detail}",
      submitFailed: "Submit failed: {detail}"
    }
  },
  dataDomain: {
  title: "Data Domains",
  newButton: "New Data Domain",
  columns: {
    code: "Code",
    name: "Name",
    primaryOrg: "Primary Org",
    description: "Description",
    enabled: "Enabled"
  },
  modal: {
    createTitle: "New Data Domain",
    editTitle: "Edit Data Domain",
    confirmDelete: "Delete data domain \"{code}\"?"
  },
  messages: {
    submitFailed: "Submit failed: {detail}",
    deleteFailed: "Delete failed: {detail}"
  },
  tooltips: {
    primaryOrg: "Primary managing organization of this data domain (optional)",
    enabled: "Disabled domains cannot be linked to new business objects / agents"
  },
  placeholders: {
    codeNew: "e.g. PROCUREMENT (uppercase letters, digits, underscore; 1-20 chars)",
    selectOrg: "Select primary organization"
  },
  validation: {
    codeFormat: "Code must be uppercase letters, digits, or underscore; 1-20 chars"
  }
},
  routingMetrics: {
  title: "Routing Layer Metrics",
  subtitle: "Hit count, latency and token cost per L1/L1C/L2/L3/L4 layer",
  layer: {
    L1: "L1 Semantic Match",
    L1C: "L1C KPI Clarification",
    L2: "L2 LLM Intent Classification",
    L3: "L3 Multi-step Chain",
    L4: "L4 LangGraph Agent Loop"
  },
  metric: {
    hitCount: "Hit Count",
    avgDuration: "Avg Latency",
    avgTokenCost: "Avg Token Cost"
  },
  chart: {
    pieTitle: "Layer Distribution",
    lineTitle: "Trend (Last 7 Days)",
    yAxisLabel: "Hit Count"
  },
  timeWindow: {
    "1d": "Last 1 Day",
    "7d": "Last 7 Days",
    "30d": "Last 30 Days"
  },
  empty: "No data",
  error: "Load failed",
  todo: {
    apiEndpoint: "TODO: backend must implement GET /api/v1/routing-metrics/snapshot endpoint"
  }
},
  dqRuleParams: {
  title: "Rule Config (Structured)",
  create: "New Structured Rule",
  mode: {
    structured: "Structured",
    custom: "Custom SQL"
  },
  fields: {
    kind: "Constraint",
    min: "Min",
    max: "Max",
    values: "Allowed Values",
    pattern: "Pattern",
    op: "Operator",
    value: "Value",
    left: "Left Column",
    right: "Right Column",
    factor: "Factor",
    refTable: "Reference Table",
    refColumn: "Reference Column"
  },
  table: {
    code: "Code",
    name: "Name",
    type: "Rule Type",
    mode: "Mode",
    params: "Rule Params",
    modeStructured: "Structured",
    modeCustom: "Custom",
    yes: "Yes",
    no: "No",
    editTitle: "Edit Rule"
  },
  form: {
    datasource: "Datasource",
    datasourcePlaceholder: "Select a datasource (auto-located when class picked first)",
    className: "Class",
    classPlaceholder: "Select an ontology class (auto-locates datasource & table)",
    targetTable: "Target Table",
    tablePlaceholder: "Select a target table",
    loadingSchema: "Loading schema…",
    ruleType: "Rule Type",
    targetColumn: "Target Column",
    threshold: "Threshold (pass rate %)",
    severity: "Severity",
    ruleExpression: "Rule Expression",
    code: "Code",
    codeAutoHint: "Auto-generated: DQ-Rule-YYYYMMDD-10-digit serial",
    name: "Name",
    nameAutoHint: "Auto-generated: Datasource-Class-RuleType (English)"
  }
},
  research: {
  checkpoint: {
    title: "Checkpoint",
    targetLabel: "This decision concerns",
    targetUnknown: "Confirm this decision",
    target: {
      intent: "Confirm the research scope",
      planning: "Confirm the research plan",
      hypothesis: "Select hypotheses to verify",
      runtime_dynamic: "Resolve the detected ambiguity",
      low_confidence_step: "Handle the failed step"
    },
    conflicts: "Ambiguities to resolve",
    conflictKind: {
      metric_ambiguous: "Metric ambiguity",
      wiki_disagree: "Knowledge conflict"
    },
    conflictKindFallback: "Item to confirm",
    confidence: "confidence",
    emptyConflicts: "No ambiguity details were returned. Click Modify to add context.",
    promptByKind: {
      wiki_disagree: "{count} knowledge conflict(s) detected. Proceed with this background context?",
      metric_ambiguous: "{count} metric ambiguity detected. Select one to use for this analysis."
    },
    openInNewTabHint: "Open in new tab",
    snippetFallback: "(no preview)",
    planSteps: "Plan steps",
    emptyPlanSteps: "No plan steps were returned. Click Modify to add a research direction.",
    candidates: "Candidate hypotheses (multi-select)",
    hypothesisSelectHint: "All hypotheses are verified by default; check items to narrow the scope.",
    unnamedItem: "(no description)",
    emptyCandidates: "No candidate hypotheses were generated this round (model unavailable or parse failure). Click Modify to add a research direction.",
    confirm: "Confirm",
    modify: "Modify",
    reject: "Reject",
    modifyPlaceholder: "Enter the revised requirement…",
    submitModify: "Submit",
    confirmHint: "Proceed with the current plan",
    modifyHint: "Add feedback; will rerun based on your input",
    rejectHint: "Skip this checkpoint, continue with the current plan",
    modifyPlanningHint: "Will rerun the planner with your feedback",
    rejectAbortHint: "Rejecting will publish the report immediately and end this turn",
    hypothesisConfirmHint: "No selection = verify all hypotheses",
    processing: "Processing…"
  },
  progress: {
    empty: "No progress yet",
    intent: "Parsing intent",
    esl: "Building execution steps",
    plan: "Planning research",
    stepStart: "Starting step",
    stepSql: "Running query",
    stepData: "Processing data",
    stepChart: "Rendering chart",
    stepDone: "Step completed",
    hypothesis: "Forming hypothesis",
    finding: "Drawing conclusion",
    report: "Generating report",
    degraded: "Budget metering degraded; gate bypassed this turn"
  },
  timeline: {
    detail: "View",
    detailTitle: "Turn details",
    role: {
      user: "You",
      agent: "AI",
      checkpoint: "Checkpoint"
    },
    status: {
      pending: "Pending",
      confirmed: "Confirmed",
      modified: "Modified",
      rejected: "Rejected"
    }
  },
  report: {
    title: "Research Report",
    empty: "No report content",
    versions: "Versions",
    back: "Back to session"
  },
  evidence: {
    title: "Execution evidence",
    step: "Step {index}",
    topNReplay: "Top-N (result rows ranked by metric, not the original chart)",
    timeRange: "Time range {start} – {end}",
    status: {
      success: "Succeeded",
      failed: "Failed",
      empty: "No data"
    }
  },
  list: {
    title: "Research",
    newQuestion: "New research",
    questionPlaceholder: "Enter your research question…",
    datasourcePlaceholder: "Select a datasource",
    modelPlaceholder: "Select a model",
    modelAuto: "Auto (smart routing)",
    start: "Start",
    empty: "No research sessions",
    open: "Open",
    report: "Report",
    compare: "Compare",
    deleteConfirm: "Delete this research session? Its turns, checkpoints and reports will be removed too. This cannot be undone.",
    deleteAriaLabel: "Delete research session: {name}",
    deleteError: "Delete failed",
    mode: {
      research: "Research",
      attribution: "Attribution",
      compare: "Compare"
    },
    modeHint: "All three share one research pipeline; they only change how the report is organised, not the analysis.",
    modeDesc: {
      research: "Executive summary → Data → Knowledge → Methodology",
      attribution: "Conclusion → Hypothesis table → Data → Alternatives",
      compare: "Comparison table → Data → Diff analysis"
    },
    history: "History",
  },
  history: {
    title: "Research history",
    back: "Back"
  },
  session: {
    title: "Research Session",
    inputPlaceholder: "Ask a follow-up…",
    send: "Send",
    streaming: "Researching…",
    error: {
      default: "Something went wrong",
      checkpoint_conflict: "Checkpoint conflict: another request already decided or expired; please refresh and retry"
    },
    report: "View report",
    back: "Back to list",
    compare: "Compare",
    complete_with_report: "Analysis complete",
    view_report: "View Report",
    sessionInfo: "Session info",
    sessionInfoTitle: "Session details",
    question: "Original question",
    mode: "Mode",
    datasource: "Datasource",
    createdAt: "Created at",
    updatedAt: "Updated at",
    close: "Close",
    timeline: "Timeline",
    timelineTitle: "Research timeline",
    stepCount: "{n} steps",
    history: "History",
    historyTitle: "Q&A history",
    historyEmpty: "No Q&A history yet",
    current: "Current"
  },
  compare: {
    title: "Compare",
    empty: "No reports to compare",
    back: "Back",
    row: {
      title: "Title",
      executiveSummary: "Executive Summary",
      findings: "Key Findings",
      methodology: "Methodology"
    },
    noReport: "No report generated",
    confidence: "Confidence"
  }
},
  workflow: {
  title: "Workflow Instances",
  approvalsTitle: "My Pending Approvals",
  submitButton: "Submit Workflow",
  refresh: "Refresh",
  cancelReason: "Cancelled from UI",
  status: {
    PENDING: "Pending",
    RUNNING: "Running",
    WAITING_APPROVAL: "Waiting for approval",
    APPROVED: "Approved",
    REJECTED: "Rejected",
    COMPLETED: "Completed",
    FAILED: "Failed",
    CANCELLED: "Cancelled",
    COMPENSATED: "Compensated",
    SUCCEEDED: "Succeeded",
    SKIPPED: "Skipped",
    TIMEOUT: "Timed out"
  },
  columns: {
    id: "ID",
    instance: "Instance",
    capability: "Capability",
    version: "Version",
    status: "Status",
    createdBy: "Submitted by",
    createdTime: "Created",
    updatedTime: "Updated",
    actions: "Actions",
    matrix: "Approval Matrix",
    subject: "Subject",
    instanceStatus: "Instance Status",
    approver: "Signed by",
    dueAt: "Due at",
    decisionNote: "Decision note"
  },
  actions: {
    view: "Details",
    cancel: "Cancel",
    cancelConfirm: "Cancel instance #{id}? Side effects already sent to external systems are not rolled back.",
    approve: "Approve",
    reject: "Reject"
  },
  detail: {
    title: "Instance Detail",
    idempotencyKey: "Idempotency key",
    errorMessage: "Error",
    steps: "Step Timeline",
    noSteps: "No steps recorded yet",
    approvals: "Approval Records"
  },
  submit: {
    title: "Submit Workflow",
    definition: "Workflow definition",
    definitionPlaceholder: "Select a published workflow definition",
    idempotencyKey: "Idempotency key",
    requestJson: "Request payload (JSON)",
    requestJsonInvalid: "Not valid JSON"
  },
  decision: {
    approveTitle: "Approve",
    rejectTitle: "Reject",
    noteLabel: "Decision note",
    notePlaceholder: "Optional; required when rejecting",
    rejectNoteRequired: "A note is required to reject"
  },
  approvals: {
    authRequiredLabel: "Cannot load approvals"
  },
  filters: {
    status: "Filter by status"
  },
  messages: {
    loadFailed: "Failed to load: {detail}",
    submitOk: "Submitted",
    submitFailed: "Submit failed: {detail}",
    cancelOk: "Cancelled",
    cancelFailed: "Cancel failed: {detail}",
    decisionOk: "Decision submitted",
    decisionFailed: "Decision failed: {detail}",
    realAuthRequired: "Approvals require a verified login identity: stub identity (X-User-Id header) can be forged by any client and must not be used for approvals. Please sign in and retry."
  }
},
  workflowDefinition: {
  title: "Workflow Definitions",
  hint: "A definition (template) determines the steps and approval tier of an instance; only published definitions show up in the submit candidate list.",
  status: {
    DRAFT: "Draft",
    PUBLISHED: "Published",
    DISABLED: "Disabled"
  },
  columns: {
    id: "ID",
    capability: "Capability",
    version: "Version",
    status: "Status",
    createdBy: "Created by",
    updatedTime: "Updated",
    actions: "Actions"
  },
  actions: {
    create: "New Definition",
    edit: "Edit",
    publish: "Publish",
    disable: "Disable",
    disabledHint: "Create a new version",
    addStep: "Add step",
    removeStep: "Remove step",
    addMatrix: "Add approval row",
    removeMatrix: "Remove approval row"
  },
  editor: {
    createTitle: "New Workflow Definition",
    editTitle: "Edit Workflow Definition",
    domainCode: "Domain code",
    capabilityCode: "Capability code",
    version: "Version",
    riskLevel: "Risk level",
    stepCode: "Step code",
    commandType: "Command type",
    requiresApproval: "Requires approval",
    matrixCode: "Matrix code",
    approverRole: "Approver role",
    approverUser: "Approver user",
    timeoutHours: "Timeout (hours)",
    matrixScope: "Match key",
    matrixScopeHint: "Approval rows are matched exactly on subject type / capability code / risk level; the capability code and risk level above are applied automatically."
  },
  filters: {
    status: "Filter by status"
  },
  validation: {
    matrixCodeRequired: "A matrix code is required once an approver role / approver user is filled in"
  },
  messages: {
    loadFailed: "Failed to load: {detail}",
    saveOk: "Saved",
    saveFailed: "Save failed: {detail}",
    publishOk: "Published",
    publishFailed: "Publish failed: {detail}",
    disableOk: "Disabled",
    disableFailed: "Disable failed: {detail}"
  }
},
  profile: {
  title: "Profile",
  authModeStubNotice: "This system currently uses stub auth (X-User-Id header) with no real login; identity below is resolved by matching the header against database users.",
  fields: {
    userId: "User ID",
    displayName: "Display Name",
    email: "Email",
    roles: "Roles",
    departments: "Organizations",
    identitySource: "Identity Source"
  },
  identityDb: "Database user",
  identityStub: "Stub fallback (no database user matched)"
},
  chase: {
    column: {
      id: "Chase",
      status: "Status",
      supplier: "Supplier",
      lines: "Lines",
      request: "Batch",
      createdBy: "Created By",
      detail: "Detail",
    },
    detail: {
      title: "Chase Draft Detail",
      status: "Status",
      chaseNo: "Chase",
      supplier: "Supplier",
      deadline: "Reply Deadline",
      request: "Batch",
      lines: "Chase Lines",
      decisions: "Decision Timeline",
      dirtyLines: "{count} line(s) with abnormal qty - verify carefully",
    },
    line: {
      poNo: "PO No",
      poLine: "Line",
      material: "Material",
      openQty: "Open Qty",
      expectedDate: "Expected",
      overdueDays: "Overdue Days",
      status: "Check",
      dirty: "Qty abnormal - verify carefully",
      normal: "Normal",
    },
    decision: {
      decision: "Action",
      actor: "Actor",
      note: "Note",
      decidedTime: "Time",
    },
    action: {
      validate: "Validate",
      validated: "Validated and submitted for approval",
      approve: "Approve",
      approved: "Approved",
      reject: "Reject",
      rejected: "Rejected",
      cancel: "Cancel",
      cancelled: "Cancelled",
      send: "Send Chase",
      sent: "Chase sent",
      done: "Done",
      note: "Note",
    },
    create: {
      button: "Create chase by supplier",
      success: "Created {count} chase draft(s) for {suppliers} supplier(s)",
      partial: "Created {count} chase draft(s); supplier {unresolved} not in unified mapping, its lines skipped",
      empty: "Select order lines to chase first",
      note: "Chase note",
    },
    export: {
      excel: "Excel",
      word: "Word",
      success: "Chase order download started",
      failed: "Failed to download the chase order",
    },
    viewList: "View chase orders",
  },
  procurement: {
  rfq: {
    title: "询价草稿",
    create: "新建询价草稿",
    submitCreate: "创建",
    loadFailed: "询价草稿加载失败",
    actionFailed: "操作失败",
    createSuccess: "草稿已创建",
    openDetail: "详情",
        selfApprovalHint: "You submitted this RFQ; approval must come from someone else (self-approval is rejected by the server).",
    col: {
      requestId: "请购单号",
      status: "状态",
      deadline: "报价截止",
      createdBy: "创建人",
      bindings: {
        title: "采购源绑定（管理台）",
        openDetail: "详情",
        loadFailed: "绑定加载失败",
        actionFailed: "操作失败",
        col: {
          className: "本体类",
          table: "源表",
          role: "角色",
          state: "状态",
          properties: "属性绑定数"
        },
        state: {
          candidate: "候选",
          confirmed: "已确认",
          expired: "已失效"
        },
        prop: {
          property: "本体属性",
          column: "源列",
          keyOrdinal: "业务键序号",
          state: "状态"
        },
        action: {
          confirm: "确认绑定",
          confirmProp: "确认",
          expire: "失效"
        },
        done: {
          confirm: "绑定已确认（版本冻结点：属性集合已冻结，改绑须先失效再建新版本）",
          confirmProp: "属性绑定已确认",
          expire: "绑定已失效"
        },
        warn: {
          confirmPropsFirst: "尚有未确认的属性绑定——源绑定确认前必须全部确认"
        },
        confirm: {
          title: "确认该源绑定？",
          description: "确认 = 版本冻结点：属性集合冻结，后续改绑须先失效再建新版本（历史保留）。",
          propTitle: "确认该属性绑定？",
          expireTitle: "失效该绑定？（生效视图立即排除该行；历史保留）"
        },
        wizard: {
          open: "新建绑定",
          title: "绑定向导",
          cancel: "取消",
          next: "下一步：属性映射",
          createBinding: "创建绑定（候选态）",
          toConfirm: "去确认",
          step1: "类与源",
          step2: "属性映射",
          step3: "完成",
          class: "本体类",
          datasource: "数据源",
          schema: "Schema",
          table: "源表",
          role: "绑定角色",
          filter: "过滤表达式（可选，白名单校验）",
          filterPlaceholder: "如 STATUS = 'ACTIVE'",
          mappingHint: "为本体属性填物理列（留空 = 该属性暂不绑定，登记为已知限制）；业务键列勾选 keyOrdinal 由确认后批量维护。",
          created: "绑定已创建（候选态）",
          createdHint: "候选绑定不被读路径消费——请在详情里确认属性映射后执行「确认绑定」（版本冻结点）。"
        }
      }
    },
    detail: {
      status: "状态",
      version: "版本",
      suppliers: "邀请供应商",
      deadline: "报价截止",
      notes: "备注"
    },
    form: {
      requestId: "请购单号",
      deadline: "报价截止时间",
      supplierKeys: "供应商统一键（逗号分隔）",
      materialKey: "物料键",
      quantity: "数量",
      unit: "单位",
      deliveryDate: "交期（YYYY-MM-DD）",
      notes: "备注"
    },
    action: {
      validate: "校验",
      cancel: "取消草稿",
      submit: "提交审批",
      approve: "通过",
      reject: "驳回",
      send: "Send RFQ"
    },
    done: {
      validate: "校验完成",
      cancel: "草稿已取消",
      submit: "已提交审批",
      approve: "已通过",
      reject: "已驳回",
      send: "RFQ sent"
    },
    confirm: {
      validate: "执行校验？（不通过将转待更正）",
      cancel: "确认取消该草稿？",
      submit: "确认提交审批？（提交后进入审批人待办）",
      approve: "确认通过？",
      reject: "确认驳回？",
      sendTitle: "Send this RFQ?",
      sendContent: "Sending is an external side effect: it goes through the ERP/SRM port (a simulator in M6-1, no real delivery). The draft becomes SENT and cannot be undone."
    },
    decisionsTitle: "决策链",
    decision: {
      decision: "动作",
      actor: "操作人",
      time: "时间",
      note: "意见"
    }
  },
  knowledge: {
    title: "采购知识检索",
    queryFailed: "检索失败",
    noEvidence: "未命中证据（换个问法或检查数据源）",
    queryPlaceholder: "例如：找出可供应不锈钢板、近 12 个月交付表现较好的供应商",
    search: "检索",
    tab: {
      query: "统一查询",
      entities: "实体解析",
      graph: "受控邻接",
      documents: "文档检索"
    },
    entity: {
      code: "统一编码",
      name: "名称",
      score: "命中强度",
      sources: "源系统",
      placeholder: "编码 / 名称关键词"
    },
    graph: {
      keyPlaceholder: "实体键（enterprise_key）",
      truncated: "结果已截断（超过边数上限）"
    },
    doc: {
      placeholder: "制度/合同问题关键词"
    },
    noDocuments: "未命中文档（检查密级权限或关键词）"
  },
  catalog: {
    title: "Procurement Agent Scenarios",
    runnable: "Runnable",
    notRunnable: "Disabled",
    loadFailed: "Failed to load scenario catalog",
    empty: "Catalog is empty (no scenario agents registered)"
  },
  copilot: {
    title: "Procurement Copilot",
    scenario: "Scenario agent",
    model: "Model (required; the backend never substitutes one)",
    placeholder: "e.g. Which suppliers can supply stainless steel plates? (Ctrl/Cmd+Enter to send)",
    send: "Send",
    empty: "No conversation yet — pick a scenario and ask a procurement question",
    loadFailed: "Failed to load scenarios/models",
    sendFailed: "Copilot request failed",
    singleTurnHint: "Each message is one independent read-only analysis (no conversation memory). The agent asks for clarification when candidates or arguments are ambiguous — resend with more detail.",
    newConversation: "New conversation",
    conversation: "Conversation",
    history: "History",
    historyEmpty: "No conversations yet",
    historyUntitled: "(Untitled conversation)",
    historyCollapse: "Collapse history",
    historySearch: "Search conversations",
    historyPin: "Pin",
    historyPinAria: "Pin conversation",
    historyPinned: "Pinned",
    historyNew: "New conversation",
    scenarioDelivery: "Pending delivery / overdue",
    scenarioDeliveryDesc: "Open quantities and overdue lines by supplier, with chase-up suggestions (source: PO lines).",
    slotMonths: "Window (months)",
    slotSupplier: "Supplier",
    slotSupplierAll: "All",
    slotOverdue: "Min overdue days",
    scenarioRun: "Run scenario",
    answerTitle: "Interpretation & suggestions",
    heroGreeting: "Hi, I am the pending-delivery analyst",
    heroSubtitle: "Built on purchase order lines: open quantities, overdue lines, and chase-up suggestions.",
    businessNow: "Business snapshot (live)",
    statOpenLines: "Open lines",
    statOpenQty: "Open qty",
    statOverdue: "Overdue lines",
    statExcluded: "Excluded rows",
    statTopSuppliers: "Top suppliers",
    deliveryHeroGreeting: "Hi, I am the delivery-tracking analyst",
    deliveryHeroSubtitle:
      "Track order delivery performance by monthly settlement cycle, and locate suppliers and orders not yet delivered.",
    deliveryBusinessNow: "Current cycle snapshot (live)",
    deliveryStatOrderRate: "Order arrival rate",
    deliveryStatQtyRate: "Qty-weighted arrival rate",
    deliveryStatOrders: "Total orders",
    deliveryStatNotArrived: "Not arrived",
    deliveryStatWindow: "Window",
    deliveryStatArrivedBreakdown: "Arrived / partial / not arrived",
    deliveryStatAllArrived: "Arrived",
    deliveryStatPartial: "Partial",
    deliveryStatTopSuppliers: "Most not-arrived suppliers",
    deliveryStatExcluded: "Excluded rows",
    tryAsk: "Try asking",
    advancedParams: "Advanced",
    hideAdvanced: "Hide advanced",
    scenarioInputPlaceholder: "Add details (supplier, material)… Ctrl/⌘+Enter to send",
    slotTime: "Time window",
    timeMonths: "By months",
    timeRange: "By date range",
    timeMonthsUnit: "months",
    /** Slot value out of range ({label}=slot name, {range}=allowed range) */
    slotOutOfRange: "{label} must be within {range}",
    slotMaterial: "Material",
    slotSite: "Site",
    searchSupplier: "Search supplier by name/code",
    searchMaterial: "Search material by name/code",
    searchSite: "Filter site by name/code",
    exportCsv: "Export lines (CSV)",
    resultsTitle: "Analysis results",
    resultsHint: "Click a tab to switch between runs in this conversation",
    contentTag: "Analysis",
    analyzing: "Analyzing, please wait…",
    analyzingTip: "This dialog closes automatically when the result is ready",
    detailContent: "Full message",
    resetParams: "Reset",
    riskLevel: "Risk level",
    riskConclusion: "Conclusion",
    pinUnavailable: "Server version does not support conversation pinning yet",
    deleteUnavailable: "Server version does not support conversation deletion yet",
    resultInTabs: "This result moved to the Results tabs above",
    scenarioFree: "Free Q&A (expert mode)",
    scenarioFreeDesc: "Pick an agent and ask freely; read-only tools, evidence-backed answers.",
    enterScenario: "Enter",
    backToScenarios: "Scenarios",
    historyDeleteConfirm: "Delete this conversation? (runs are kept)",
    historyDeleteAria: "Delete conversation",
    resumed: "Follow-up",
    openTrace: "Open trace",
    viewPendingDeliveryLines: "View open lines",
    traceTitle: "Execution trace",
    traceEmpty: "No steps were recorded for this run",
    traceFailed: "Failed to load trace",
    tokens: "Tokens"
  },
  featureAccess: {
    deniedTitle: "Access denied",
    deniedDescription: "Your account lacks access to the tables required by this feature. Contact an administrator for a grant."
  },
},
  pendingDelivery: {
    title: "Pending delivery lines",
    subtitle: "Open purchase order lines (filter by time, supplier, material, site)",
    slotTime: "Time window",
    timeMonthsUnit: "months",
    slotSupplier: "Supplier",
    slotMaterial: "Material",
    slotSite: "Site",
    slotOverdue: "Min overdue days",
    searchSupplier: "Search supplier by name/code",
    searchMaterial: "Search material by name/code",
    searchSite: "Search site by name/code",
    query: "Query",
    reset: "Reset",
    listTitle: "Open lines",
    sortHint: "sorted by open quantity desc",
    footerNote: "Basis: open qty = ordered − received; source rows with implausible quantities (open qty ≥ 1,000,000) are excluded.",
    columns: {
      poNo: "PO number",
      material: "Material",
      supplier: "Supplier",
      openQty: "Open qty",
      overdueDays: "Overdue days",
      expectedDate: "Expected date",
    },
  },
  docQaCitation: {
    page: "Page {page}",
    openSource: "View source document",
    openSourceAria: "Open source document: {name}",
    versionBadge: "v{versionId}",
    versionBadgeTitle: "Citation is pinned to historical version v{versionId}; click to view that version"
  },
  documents: {
    citation: {
      hasImage: "Contains image",
      openImage: "Open image"
    }
  },
  documentPreviewPage: {
    title: "Document preview",
    frameTitle: "Document preview content",
    missingKey: "Missing document identifier; preview cannot be opened",
    loadFailed: "Preview failed to load; use Source instead",
  },
  document: {
    viewSource: "Source",
    preview: "Preview",
    vectorize: "Vectorize",
    vectorized: "Vectorized",
    notVectorized: "Not vectorized",
    aiEnabled: "Enabled: this document is used in knowledge retrieval and AI answers",
    aiDisabled: "Disabled: this document is excluded from knowledge retrieval and AI answers",
    vectorizeSuccess: "Vectorized: {chunks} chunks",
    workbookReview: "Work Instruction Review"
  },
  workbookReview: {
    title: "Work Instruction Review",
    catalogId: "Document ID",
    backToDocuments: "Back to documents",
    adminOnly: "Decisions, issue resolution and template re-selection are admin-only; you are in read-only mode.",
    loadFailed: "Failed to load the review bundle",
    invalidCatalogId: "Invalid document ID",
    conflict: "The graphic relation was already reviewed by someone else; please refresh and retry",
    decideFailed: "Review submission failed; please refresh and retry",
    confirmed: "Graphic relation confirmed",
    rejected: "Graphic relation rejected",
    batchDone: "Batch review done: {ok} succeeded, {failed} failed",
    issueResolved: "Issue code resolved",
    resolveFailed: "Failed to resolve the issue code",
    templateApplied: "Re-ran the association with template {key}",
    reassignFailed: "Failed to re-select the template",
    templateUnmatched: "The layout was not recognized (or confidence is low); pick a template manually and re-run the association",
    templateSelect: "Select a template",
    templateReselect: "Re-run association",
    evidenceTitle: "Graphic evidence",
    evidenceEmpty: "No graphic evidence",
    relationsTitle: "Graphic relation candidates",
    relationsEmpty: "No graphic relation candidates",
    issuesTitle: "Issue codes",
    issuesEmpty: "No issue codes",
    figureNo: "Figure no.",
    role: "Role",
    matchBasis: "Match basis",
    evidenceLocation: "Evidence location",
    reviewStatus: "Review status",
    action: "Action",
    confirm: "Confirm",
    reject: "Reject",
    batchConfirm: "Batch confirm",
    batchReject: "Batch reject",
    selectedCount: "{count} selected",
    resolveIssue: "Mark resolved",
    extractedText: "Extracted text",
    objectRole: "Object role",
    sourceType: "Source"
  },
  semanticRelease: {
    title: "Semantic Releases",
    version: "Version",
    domain: "Domain",
    globalScope: "Global",
    status: "Status",
    schemaVersion: "Manifest schema",
    manifestHash: "Manifest hash",
    activatedTime: "Activated at",
    createdBy: "Created by",
    actions: "Actions",
    detail: "Detail",
    validate: "Validate",
    activate: "Activate",
    archive: "Archive",
    rollback: "Rollback",
    activateConfirm: "Activating archives other releases in this domain. Continue?",
    archiveConfirm: "Archived releases cannot be re-activated. Continue?",
    adminOnly: "Only admins can perform publish write operations; this is a read-only view.",
    domainPlaceholder: "Filter by domain code, e.g. PROCUREMENT",
    createDraft: "Compile draft",
    manifestSummary: "Manifest summary",
    checks: "Validation checks",
    checkCode: "Check",
    severity: "Severity",
    result: "Result",
    checkDetail: "Detail",
    noChecks: "No checks yet (draft not validated)",
    note: "Note",
    versionRequired: "Version is required",
    versionHint: "Version must be unique within scope, e.g. 2026.11.22-1",
    domainHint: "Empty = global snapshot; set a domain code for a scoped snapshot",
    draftWithBlockers: "Draft created with {count} blocker(s) — must be cleared before activation",
    opSuccess: "Done",
    opSuccessWithWarnings: "Done ({count} warning(s))",
    rollbackTitle: "Rollback to {version}",
    rollbackExplain: "Rollback creates a NEW copy from that historical snapshot; the old version number is not reused.",
    newVersion: "New version",
    rollbackVersionHint: "Give this rollback copy a new version so it is identifiable in history"
  },
  contractClauses: {
    title: "Contract Clause Candidate Review",
    forbidden: "Contract clause candidates are governance data; admins only.",
    loadFailed: "Failed to load clause candidates",
    allStatuses: "All statuses",
    clauseNo: "Clause No.",
    clauseTitle: "Title",
    clauseType: "Type",
    pageNumber: "Page",
    pageLabel: "Page {page}",
    confidence: "Confidence",
    status: "Status",
    reviewedBy: "Reviewed by",
    source: "Source",
    openSource: "Open",
    actions: "Actions",
    accept: "Accept",
    reject: "Reject",
    acceptTitle: "Accept clause candidate",
    rejectTitle: "Reject clause candidate",
    submitAccept: "Accept clause",
    submitReject: "Reject clause",
    notePlaceholder: "Optional: review note (audit only)",
    reviewed: "Decision saved"
  },
  documentRelationReview: {
    title: "Document Relation Review",
    forbidden: "Document relation candidates are governance data; admins only.",
    loadFailed: "Failed to load pending relation candidates",
    allStatuses: "All statuses",
    documentId: "Document",
    entityType: "Entity type",
    entityKey: "Entity",
    relationType: "Relation type",
    confidence: "Confidence",
    reason: "Reason",
    status: "Status",
    actions: "Actions",
    accept: "Accept",
    reject: "Reject",
    reviewed: "Review saved"
  },
  discoveryReview: {
    title: "Discovery Review (G5 sign-off)",
    adminOnly: "Candidates and decisions are governance actions; admins only.",
    runPlaceholder: "Select a discovery run",
    noRun: "No discovery run yet (trigger a profiling run first)",
    candidates: "Candidates",
    findings: "Findings",
    candidateType: "Candidate type",
    findingType: "Finding type",
    target: "Target",
    confidence: "Confidence",
    evidence: "Evidence",
    severity: "Severity",
    detail: "Detail",
    status: "Status",
    note: "Note",
    action: "Decision",
    accept: "Accept",
    reject: "Reject",
    needsEvidence: "Need evidence",
    acknowledge: "Acknowledge",
    resolve: "Resolve",
    ignore: "Ignore",
    reopen: "Reopen",
    decided: "Decision saved",
    progress: "Decided {judged} / {total}",
    decideTitle: "Decision",
    runDetail: "Run detail",
    started: "Started",
    model: "Model",
    noRunsHint: "No discovery runs available (or no permission) — trigger a profiling run first",
    notePlaceholder: "Note (reject reason / evidence needed / owner)",
    linked: "Linked ontology",
    linkOntology: "Link ontology",
    linkTitle: "Link to ontology object",
    linkClass: "Class",
    linkProperty: "Property",
    linkMetric: "Metric",
    linkClassFirst: "Pick a class first",
    linkPick: "Pick the object",
    linkPickFirst: "Pick an object first",
    linkSaved: "Link saved",
    existingMatch: "Class {name} already exists — open it to update",
    openOntology: "Open ontology admin",
    noMatchHint: "No matching class yet — create it in ontology admin, then link here"
  },
  discoveryAdmin: {
    title: "Ontology Discovery (source → snapshot → run → review)",
    tabSources: "Sources",
    tabRuns: "Runs",
    tabReview: "Review",
    sourceName: "Name",
    datasource: "Datasource",
    owner: "Owner",
    schemaOwner: "Schema owner (optional)",
    schemaOwnerHint: "Oracle only (e.g. THBI); leave empty otherwise",
    status: "Status",
    snapshots: "Snapshots",
    action: "Actions",
    capture: "Capture snapshot",
    monitor: "Monitor changes",
    monitorChanged: "Schema changed; run #{runId} started",
    monitorUnchanged: "No schema change; no run started (no LLM cost)",
    disable: "Disable",
    enable: "Enable",
    createSource: "Register source",
    note: "Note",
    opSuccess: "Done",
    snapshotCaptured: "Snapshot #{id}: {tables} tables (reused={reused})",
    startRun: "Start run",
    runStarted: "Run #{id} accepted (running in background)",
    source: "Source",
    snapshot: "Snapshot",
    model: "Model",
    started: "Started",
    error: "Error",
    tables: "Tables (empty = all)",
    tablesHint: "Specify tables explicitly; all tables is expensive; search by table or column name",
    tablesHidden: "{count} unprofilable table(s) hidden (Oracle recycle-bin objects etc.)",
    tablesColumnHit: "has column {column}",
    tablesPlaceholder: "Pick tables from the latest snapshot",
    withCandidates: "Generate candidates (LLM)",
    editPolicy: "Edit policy",
    policyTables: "Only these tables (optional)",
    policyTablesHint: "Comma separated; empty = all tables of the owner. Large schemas (e.g. ZJTH 1695 tables) must be scoped or exceed the 4MB snapshot limit"
  },
  dictionaryConfig: {
    title: "Dictionary Config",
    dictType: "Dictionary Type",
    code: "Code",
    name: "Name",
    sortOrder: "Sort Order",
    enabled: "Enabled",
    remark: "Remark",
    actions: "Actions",
    add: "Add",
    edit: "Edit",
    delete: "Delete",
    createTitle: "Add Dictionary Item",
    editTitle: "Edit Dictionary Item",
    codeRequired: "Please enter a code",
    nameRequired: "Please enter a name",
    deleteConfirm: "Delete this dictionary item?",
    saveFailed: "Save failed",
    loadFailed: "Load failed",
    adminOnly: "Admin only (read-only for current account)",
    refresh: "Refresh",
    created: "Created",
    updated: "Updated",
    deleted: "Deleted",
    duplicateCode: "Code already exists (must be unique within the type)",
  },
  home: {
    loading: "Loading dashboard…",
    loadError: "Failed to load the dashboard. Please retry.",
    greeting: {
      morning: "Good morning, {name}",
      afternoon: "Good afternoon, {name}",
      evening: "Good evening, {name}",
      dateLabel: "Today is {date}",
    },
    sections: {
      favorites: "Favorites",
      approvals: "Approvals",
      recentQuestions: "Recent Questions",
      copilot: "Common Agents",
      ontologyAssets: "Ontology Assets",
    },
    metrics: {
      documentCount: "Documents",
      pendingApproval: "Pending My Approval",
      qualityIssues: "Quality Issues",
      ontologyAssets: "Ontology Assets",
      datasourceCount: "Data Sources",
    },
    favorites: {
      empty: "No favorites yet — click ☆ in the sidebar to add",
      addFavorite: "Add favorite",
      removeFavorite: "Remove {name} from favorites",
      saveError: "Failed to save favorites. Please retry.",
    },
    format: {
      unknown: "—",
      today: "Today",
      yesterday: "Yesterday",
      daysAgo: "{n} days ago",
      noDueDate: "No deadline",
      dueInDays: "{n} days left",
      dueToday: "Due today",
      overdueDays: "Overdue by {n} days",
    },
    approvals: {
      empty: "No pending approvals",
      unavailable: "Approval data is unavailable (a verified account is required)",
    },
    recent: {
      empty: "No questions yet",
      source: {
        chat: "Chat",
        copilot: "Procurement Copilot",
      },
    },
    copilot: {
      none: "No agent data to show yet",
      unavailable: "Data source unavailable",
      noOrders: "You have no purchase order data yet, so there is no delivery tracking data to show.",
      scopeTag: "My purchase order scope",
      asOf: "Data as of {date}",
      totalRow: "Total",
      columns: {
        supplier: "Supplier",
        arrivalRate: "Arrival rate",
        overdueCount: "Overdue",
      },
    },
    ontology: {
      empty: "No accessible data sources",
      unbound: "Unbound (not linked to any data source)",
      totals: "All data sources total",
      datasourceCount: "{count} visible data sources",
      sumNote: "Row totals may differ from the overall total: classes can be counted more than once when the same physical table appears in multiple data sources.",
      columns: {
        datasource: "Data source",
        ontologyClass: "Ontology",
        property: "Properties",
        metric: "Metrics",
        kpi: "KPIs",
        join: "Joins",
        relation: "Relations",
      },
    },
  },
} as const;
