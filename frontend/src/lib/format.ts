/**
 * 通用格式化工具
 * 提供 className 合并、时间格式化、结构化结果摘要和 CSV 导出工具函数
 */
export function cn(...classes: Array<string | false | null | undefined>) {
  return classes.filter(Boolean).join(" ");
}

export function formatTime(timestamp: number) {
  return new Intl.DateTimeFormat("zh-CN", {
    hour: "2-digit",
    minute: "2-digit",
  }).format(timestamp);
}

export function summarizeResult(data: unknown): string {
  if (Array.isArray(data)) {
    return data.length > 0 ? `查询完成，共 ${data.length} 行结果。` : "查询完成，结果为空。";
  }

  if (data && typeof data === "object") {
    const record = data as Record<string, unknown>;
    if (record.kind === "query_result" && typeof record.summary === "string") {
      return record.summary;
    }
    if (record.kind === "clarification" && typeof record.message === "string") {
      return record.message;
    }
    if (record.kind === "message" && typeof record.message === "string") {
      return record.message;
    }
    return "查询完成，已返回结构化结果。";
  }

  if (data === null || data === undefined || data === "") {
    return "查询完成，结果为空。";
  }

  return `查询完成：${String(data)}`;
}

export function toClipboardText(value: unknown) {
  if (typeof value === "string") return value;
  return JSON.stringify(value, null, 2);
}

export function rowsToCsv(rows: Array<Record<string, unknown>>, columns: string[]): string {
  const escapeCell = (val: unknown) => {
    const str = val === null || val === undefined ? "" : String(val);
    if (/[",\n\r]/.test(str)) {
      return `"${str.replace(/"/g, '""')}"`;
    }
    return str;
  };
  const header = columns.map(escapeCell).join(",");
  const body = rows.map((row) => columns.map((col) => escapeCell(row[col])).join(","));
  // Prefix UTF-8 BOM so Microsoft Excel opens Chinese characters cleanly
  return `\uFEFF${[header, ...body].join("\r\n")}`;
}
