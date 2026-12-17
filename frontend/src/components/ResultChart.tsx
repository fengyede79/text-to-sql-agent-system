/**
 * 轻量零依赖 SVG 数据可视化组件
 * 根据后端推荐的 ChartSpec 自动渲染 KPI 指标卡、柱状图、折线图或占比条形图
 */
import type { ChartSpec } from "../types/agent";

const PALETTE = ["#3f624d", "#20201d", "#9a5b32", "#5c7a67", "#7c6a52", "#b44b3e"];

function toNum(val: unknown): number {
  if (typeof val === "number" && Number.isFinite(val)) return val;
  if (typeof val === "string") {
    const parsed = Number(val.replace(/,/g, ""));
    if (Number.isFinite(parsed)) return parsed;
  }
  return 0;
}

function fmtNum(val: number): string {
  if (Math.abs(val) >= 10000) {
    return `${(val / 10000).toFixed(2)}万`;
  }
  if (Math.abs(val - Math.round(val)) < 1e-6) {
    return Math.round(val).toLocaleString("zh-CN");
  }
  return val.toLocaleString("zh-CN", { maximumFractionDigits: 2 });
}

export function ResultChart({
  rows,
  chart,
}: {
  rows: Array<Record<string, unknown>>;
  chart: ChartSpec;
}) {
  const yFields = chart.y_fields ?? [];
  const xField = chart.x_field ?? "";
  if (rows.length === 0 || yFields.length === 0) return null;

  // 1. KPI Cards
  if (chart.chart_type === "kpi") {
    const row = rows[0];
    return (
      <div className="grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-3">
        {yFields.map((field) => (
          <div key={field} className="border border-ink/10 bg-[#fffaf1] p-4">
            <div className="text-xs font-medium text-ink/55">{field}</div>
            <div className="mt-2 font-mono text-2xl font-semibold text-ink">
              {fmtNum(toNum(row[field]))}
            </div>
          </div>
        ))}
      </div>
    );
  }

  const primaryY = yFields[0];
  const points = rows.slice(0, 20).map((row, idx) => ({
    label: String(row[xField] ?? `#${idx + 1}`),
    value: toNum(row[primaryY]),
  }));
  const maxVal = Math.max(...points.map((p) => Math.abs(p.value)), 1);

  // 2. Pie / Share breakdown
  if (chart.chart_type === "pie") {
    const total = points.reduce((acc, p) => acc + Math.max(0, p.value), 0) || 1;
    return (
      <div className="space-y-3 p-4">
        <div className="text-xs font-semibold text-ink/60">
          {primaryY} 占比分布
        </div>
        <div className="space-y-2.5">
          {points.map((pt, idx) => {
            const pct = (Math.max(0, pt.value) / total) * 100;
            return (
              <div key={pt.label} className="space-y-1">
                <div className="flex items-center justify-between text-xs text-ink/80">
                  <span className="truncate font-medium">{pt.label}</span>
                  <span className="font-mono text-ink/65">
                    {fmtNum(pt.value)} ({pct.toFixed(1)}%)
                  </span>
                </div>
                <div className="h-2.5 w-full overflow-hidden bg-ink/8">
                  <div
                    className="h-full transition-all"
                    style={{
                      width: `${Math.max(2, pct)}%`,
                      backgroundColor: PALETTE[idx % PALETTE.length],
                    }}
                  />
                </div>
              </div>
            );
          })}
        </div>
      </div>
    );
  }

  // 3. Line Chart (SVG)
  if (chart.chart_type === "line" && points.length >= 2) {
    const width = 640;
    const height = 220;
    const padX = 48;
    const padY = 24;
    const plotW = width - padX * 2;
    const plotH = height - padY * 2;

    const coords = points.map((pt, i) => {
      const x = padX + (i / (points.length - 1)) * plotW;
      const y = padY + plotH - (pt.value / maxVal) * plotH;
      return { ...pt, x, y };
    });
    const pathD = coords
      .map((c, i) => `${i === 0 ? "M" : "L"} ${c.x.toFixed(1)} ${c.y.toFixed(1)}`)
      .join(" ");

    return (
      <div className="p-4">
        <div className="mb-2 text-xs font-semibold text-ink/60">{primaryY} 趋势</div>
        <svg viewBox={`0 0 ${width} ${height}`} className="h-56 w-full">
          <line x1={padX} y1={padY + plotH} x2={width - padX} y2={padY + plotH} stroke="#20201d" strokeOpacity="0.18" />
          <path d={pathD} fill="none" stroke="#3f624d" strokeWidth="2.5" />
          {coords.map((c) => (
            <g key={c.label}>
              <circle cx={c.x} cy={c.y} r="4" fill="#3f624d" />
              <title>{`${c.label}: ${fmtNum(c.value)}`}</title>
              <text
                x={c.x}
                y={height - 6}
                textAnchor="middle"
                fontSize="10"
                fill="#20201d"
                fillOpacity="0.6"
              >
                {c.label.length > 8 ? `${c.label.slice(0, 7)}…` : c.label}
              </text>
            </g>
          ))}
        </svg>
      </div>
    );
  }

  // 4. Default Bar Chart
  return (
    <div className="space-y-2.5 p-4">
      <div className="text-xs font-semibold text-ink/60">
        {primaryY}（按 {xField || "类别"}）
      </div>
      {points.map((pt, idx) => {
        const widthPct = Math.max(2, (Math.abs(pt.value) / maxVal) * 100);
        return (
          <div key={`${pt.label}-${idx}`} className="grid grid-cols-[110px_minmax(0,1fr)_84px] items-center gap-3 text-xs">
            <span className="truncate text-ink/80" title={pt.label}>
              {pt.label}
            </span>
            <div className="h-5 w-full bg-ink/6">
              <div
                className="h-full transition-all"
                style={{
                  width: `${widthPct}%`,
                  backgroundColor: PALETTE[idx % PALETTE.length],
                }}
              />
            </div>
            <span className="text-right font-mono text-ink/70">{fmtNum(pt.value)}</span>
          </div>
        );
      })}
    </div>
  );
}
