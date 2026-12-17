/**
 * 查询结果展示组件
 * 支持表格/图表切换、查看与复制 SQL、导出 CSV、以及缓存命中与 RLS 权限提示
 */
import {
  BarChart3,
  Check,
  Code2,
  Copy,
  Database,
  Download,
  ShieldCheck,
  Table2,
  Zap,
} from "lucide-react";
import { useState } from "react";
import { cn, rowsToCsv } from "../lib/format";
import type { ChartSpec, StructuredQueryResult } from "../types/agent";
import { ResultChart } from "./ResultChart";

function isStructuredQueryResult(data: unknown): data is StructuredQueryResult {
  return (
    Boolean(data) &&
    typeof data === "object" &&
    (data as Record<string, unknown>).kind === "query_result" &&
    Array.isArray((data as Record<string, unknown>).rows)
  );
}

function normalizeRows(data: unknown): Array<Record<string, unknown>> {
  if (isStructuredQueryResult(data)) {
    return data.rows;
  }

  if (Array.isArray(data)) {
    return data.map((item, index) =>
      item && typeof item === "object" && !Array.isArray(item)
        ? (item as Record<string, unknown>)
        : { 序号: index + 1, 值: item },
    );
  }

  if (data && typeof data === "object") {
    const rec = data as Record<string, unknown>;
    if (rec.kind === "clarification" || rec.kind === "message") {
      return [];
    }
    return [rec];
  }

  return [{ 值: data ?? "" }];
}

function formatCell(value: unknown) {
  if (value === null || value === undefined) return "-";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

export function ResultTable({ data }: { data: unknown }) {
  const structured = isStructuredQueryResult(data) ? data : null;
  const rows = normalizeRows(data);
  const chart: ChartSpec | undefined = structured?.chart;
  const sql = structured?.sql;
  const cacheHit = Boolean(structured?.cache_hit);
  const rlsApplied = structured?.rls_applied ?? [];

  const hasChart = Boolean(
    chart && chart.chart_type !== "table" && (chart.y_fields?.length ?? 0) > 0 && rows.length > 0,
  );

  const [viewMode, setViewMode] = useState<"table" | "chart">(hasChart ? "chart" : "table");
  const [showSql, setShowSql] = useState(false);
  const [copiedSql, setCopiedSql] = useState(false);

  const columns = Array.from(
    rows.reduce((keys, row) => {
      Object.keys(row).forEach((key) => keys.add(key));
      return keys;
    }, new Set<string>()),
  );

  if (columns.length === 0 && !sql) {
    return null;
  }

  const copySql = async () => {
    if (!sql) return;
    await navigator.clipboard.writeText(sql);
    setCopiedSql(true);
    setTimeout(() => setCopiedSql(false), 1600);
  };

  const downloadCsv = () => {
    if (rows.length === 0 || columns.length === 0) return;
    const csv = rowsToCsv(rows, columns);
    const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `query-result-${Date.now()}.csv`;
    anchor.click();
    URL.revokeObjectURL(url);
  };

  return (
    <section className="mt-4 overflow-hidden border border-ink/10 bg-white/75 shadow-line">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-ink/10 px-4 py-3">
        <div className="flex flex-wrap items-center gap-2 text-sm font-semibold text-ink">
          <Database className="h-4 w-4 text-moss" aria-hidden="true" />
          查询结果
          <span className="text-xs font-normal text-ink/50">({rows.length} 行)</span>
          {cacheHit && (
            <span className="inline-flex items-center gap-1 border border-moss/30 bg-moss/10 px-2 py-0.5 text-[11px] font-medium text-moss">
              <Zap className="h-3 w-3" aria-hidden="true" />
              缓存命中
            </span>
          )}
          {rlsApplied.length > 0 && (
            <span
              className="inline-flex items-center gap-1 border border-ink/15 bg-ink/5 px-2 py-0.5 text-[11px] font-medium text-ink/70"
              title={rlsApplied.join(" ; ")}
            >
              <ShieldCheck className="h-3 w-3 text-moss" aria-hidden="true" />
              行级权限已生效
            </span>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-1.5 text-xs">
          {hasChart && (
            <div className="inline-flex border border-ink/15 bg-parchment/60 p-0.5">
              <button
                type="button"
                onClick={() => setViewMode("chart")}
                className={cn(
                  "inline-flex items-center gap-1 px-2 py-1 transition",
                  viewMode === "chart" ? "bg-ink text-parchment" : "text-ink/65 hover:text-ink",
                )}
              >
                <BarChart3 className="h-3.5 w-3.5" aria-hidden="true" />
                图表
              </button>
              <button
                type="button"
                onClick={() => setViewMode("table")}
                className={cn(
                  "inline-flex items-center gap-1 px-2 py-1 transition",
                  viewMode === "table" ? "bg-ink text-parchment" : "text-ink/65 hover:text-ink",
                )}
              >
                <Table2 className="h-3.5 w-3.5" aria-hidden="true" />
                表格
              </button>
            </div>
          )}

          {sql && (
            <button
              type="button"
              onClick={() => setShowSql((prev) => !prev)}
              className="inline-flex items-center gap-1 border border-ink/15 bg-white/70 px-2.5 py-1.5 text-ink/75 transition hover:border-moss/40 hover:text-ink"
            >
              <Code2 className="h-3.5 w-3.5" aria-hidden="true" />
              {showSql ? "隐藏 SQL" : "查看 SQL"}
            </button>
          )}

          {rows.length > 0 && columns.length > 0 && (
            <button
              type="button"
              onClick={downloadCsv}
              className="inline-flex items-center gap-1 border border-ink/15 bg-white/70 px-2.5 py-1.5 text-ink/75 transition hover:border-moss/40 hover:text-ink"
            >
              <Download className="h-3.5 w-3.5" aria-hidden="true" />
              导出 CSV
            </button>
          )}
        </div>
      </div>

      {showSql && sql && (
        <div className="border-b border-ink/10 bg-[#20201d] px-4 py-3 text-xs text-[#f6f0e4]">
          <div className="mb-1.5 flex items-center justify-between text-[11px] text-[#f6f0e4]/60">
            <span>执行 SQL</span>
            <button
              type="button"
              onClick={copySql}
              className="inline-flex items-center gap-1 text-[#f6f0e4]/80 hover:text-white"
            >
              {copiedSql ? <Check className="h-3 w-3" /> : <Copy className="h-3 w-3" />}
              {copiedSql ? "已复制" : "复制 SQL"}
            </button>
          </div>
          <pre className="overflow-x-auto whitespace-pre-wrap font-mono leading-5">{sql}</pre>
        </div>
      )}

      {viewMode === "chart" && hasChart && chart ? (
        <ResultChart rows={rows} chart={chart} />
      ) : columns.length > 0 ? (
        <div className="max-h-[360px] overflow-auto">
          <table className="min-w-full border-separate border-spacing-0 text-left text-sm">
            <thead className="sticky top-0 z-10 bg-[#efe6d8]">
              <tr>
                {columns.map((column) => (
                  <th
                    key={column}
                    scope="col"
                    className="border-b border-ink/10 px-4 py-3 font-semibold text-ink/70"
                  >
                    {column}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, rowIndex) => (
                <tr key={rowIndex} className="odd:bg-white/45 even:bg-white/20">
                  {columns.map((column) => (
                    <td key={column} className="border-b border-ink/5 px-4 py-3 text-ink/80">
                      {formatCell(row[column])}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </section>
  );
}
