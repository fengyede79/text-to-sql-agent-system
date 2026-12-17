/**
 * 聊天消息气泡组件
 * 组合展示用户问题、智能体回复、澄清快捷回复、执行流程和结果表格/图表
 */
import { Bot, Copy, HelpCircle, UserRound } from "lucide-react";
import { ResultTable } from "./ResultTable";
import { StepRail } from "./StepRail";
import { cn, formatTime, toClipboardText } from "../lib/format";
import type { ChatMessage, ClarificationPayload } from "../types/agent";

function isClarification(data: unknown): data is ClarificationPayload {
  return (
    Boolean(data) &&
    typeof data === "object" &&
    (data as Record<string, unknown>).kind === "clarification"
  );
}

export function MessageBubble({
  message,
  onQuickReply,
}: {
  message: ChatMessage;
  onQuickReply?: (text: string) => void;
}) {
  const isUser = message.role === "user";
  const clarification = isClarification(message.result) ? message.result : null;

  const copy = async () => {
    const text = message.result ? toClipboardText(message.result) : message.content;
    await navigator.clipboard.writeText(text);
  };

  return (
    <article className={cn("group flex gap-3", isUser && "justify-end")}>
      {!isUser && (
        <div className="mt-1 grid h-9 w-9 shrink-0 place-items-center rounded-full bg-ink text-parchment">
          <Bot className="h-4 w-4" aria-hidden="true" />
        </div>
      )}

      <div className={cn("max-w-[920px] flex-1", isUser && "flex max-w-[760px] justify-end")}>
        <div
          className={cn(
            "relative border px-5 py-4 shadow-line",
            isUser
              ? "border-ink/80 bg-ink text-parchment"
              : "border-ink/10 bg-[#fffaf1]/78 text-ink backdrop-blur",
          )}
        >
          <div className="flex items-start justify-between gap-3">
            <p className="whitespace-pre-wrap text-[15px] leading-7">{message.content}</p>
            {!isUser && message.status !== "streaming" && (
              <button
                type="button"
                onClick={copy}
                className="shrink-0 rounded-full p-1.5 text-ink/45 opacity-0 outline-none transition hover:bg-ink/5 hover:text-ink focus:opacity-100 focus:ring-2 focus:ring-moss/40 group-hover:opacity-100"
                title="复制"
                aria-label="复制"
              >
                <Copy className="h-4 w-4" aria-hidden="true" />
              </button>
            )}
          </div>

          {message.error && (
            <div className="mt-3 border border-tomato/30 bg-tomato/10 px-3 py-2 text-sm text-tomato">
              {message.error}
            </div>
          )}

          {clarification && (clarification.questions?.length ?? 0) > 0 && (
            <div className="mt-3 space-y-2 border border-moss/25 bg-moss/5 p-3">
              <div className="flex items-center gap-1.5 text-xs font-semibold text-moss">
                <HelpCircle className="h-3.5 w-3.5" aria-hidden="true" />
                请补充以下信息（可直接回复，上下文将自动承接）
              </div>
              <ul className="space-y-1.5 text-sm text-ink/80">
                {clarification.questions?.map((q, idx) => (
                  <li key={idx} className="flex items-center justify-between gap-2">
                    <span>• {q}</span>
                    {onQuickReply && (
                      <button
                        type="button"
                        onClick={() => onQuickReply(q)}
                        className="shrink-0 border border-ink/15 bg-white/75 px-2 py-0.5 text-xs text-ink/70 hover:border-moss hover:text-ink"
                      >
                        填入回复
                      </button>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {!isUser && <StepRail steps={message.steps} />}
          {!isUser && message.result !== undefined && !clarification && (
            <ResultTable data={message.result} />
          )}

          <div
            className={cn(
              "mt-3 text-xs",
              isUser ? "text-parchment/55" : "text-ink/45",
            )}
          >
            {formatTime(message.createdAt)}
          </div>
        </div>
      </div>

      {isUser && (
        <div className="mt-1 grid h-9 w-9 shrink-0 place-items-center rounded-full bg-moss text-white">
          <UserRound className="h-4 w-4" aria-hidden="true" />
        </div>
      )}
    </article>
  );
}
