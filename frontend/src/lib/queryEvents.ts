import type { AgentEvent } from "../types/agent";

type RawEnvelopeEvent =
  | {
      type: "progress";
      payload?: {
        step?: string;
        status?: "running" | "success" | "error";
      };
    }
  | {
      type: "result";
      payload?: {
        data?: unknown;
      };
    }
  | {
      type: "error";
      payload?: {
        message?: string;
      };
    }
  | {
      type: "completed";
      payload?: Record<string, unknown>;
    };

export function normalizeEnvelopeEvent(raw: RawEnvelopeEvent): AgentEvent | null {
  if (raw.type === "completed") {
    return null;
  }

  if (raw.type === "progress") {
    return {
      type: "progress",
      step: raw.payload?.step ?? "处理中",
      status: raw.payload?.status ?? "running",
    };
  }

  if (raw.type === "result") {
    return {
      type: "result",
      data: raw.payload?.data,
    };
  }

  return {
    type: "error",
    message: raw.payload?.message ?? "查询失败",
  };
}
