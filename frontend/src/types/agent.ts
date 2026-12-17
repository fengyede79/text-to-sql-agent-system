/**
 * 智能体类型定义
 * 定义问数智能体前端使用的 SSE 事件、流程步骤、图表规范、会话与聊天消息类型
 */
export type ProgressStatus = "running" | "success" | "error";

export type ProgressEvent = {
  type: "progress";
  step: string;
  status: ProgressStatus;
};

export type ResultEvent = {
  type: "result";
  data: unknown;
};

export type ErrorEvent = {
  type: "error";
  message: string;
};

export type AgentEvent = ProgressEvent | ResultEvent | ErrorEvent;

export type StepState = {
  step: string;
  status: ProgressStatus;
  updatedAt: number;
};

export type ChartSpec = {
  chart_type: "kpi" | "bar" | "line" | "pie" | "table";
  title?: string;
  x_field?: string | null;
  y_fields?: string[];
};

export type StructuredQueryResult = {
  kind: "query_result";
  rows: Array<Record<string, unknown>>;
  sql?: string;
  summary?: string;
  chart?: ChartSpec;
  cache_hit?: boolean;
  rls_applied?: string[];
};

export type ClarificationPayload = {
  kind: "clarification";
  message?: string;
  questions?: string[];
  missing_slots?: string[];
  reason?: string;
};

export type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  content: string;
  createdAt: number;
  status?: "streaming" | "done" | "error";
  steps?: StepState[];
  result?: unknown;
  error?: string;
};

export type ChatSession = {
  id: string;
  title: string;
  updatedAt: number;
  messages: ChatMessage[];
};
