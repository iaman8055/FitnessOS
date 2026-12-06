"use client";

import { AlertTriangle, Check, CheckCheck, Clock, Send } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";

import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Field, Select, Textarea } from "@/components/ui/controls";
import { Input } from "@/components/ui/input";
import { leadError } from "@/features/leads/api";
import { formatDateTime } from "@/lib/format";
import { cn } from "@/lib/utils";

import { useSendMessage, useTemplates, type SendRules, type WaMessage, type WaTemplate } from "./api";

function StatusIcon({ m }: { m: WaMessage }) {
  if (m.direction === "in") return null;
  const label = { queued: "Sending", sent: "Sent", delivered: "Delivered", read: "Read", failed: "Failed", received: "" }[m.status];
  const Icon = m.status === "failed" ? AlertTriangle : m.status === "queued" ? Clock : m.status === "sent" ? Check : CheckCheck;
  return <Icon aria-label={label} className={cn("inline size-3.5", m.status === "read" && "text-info", m.status === "failed" && "text-danger")} />;
}

export function ChatThread({ messages }: { messages: WaMessage[] }) {
  const end = useRef<HTMLDivElement>(null);
  const last = messages.at(-1)?.id;
  useEffect(() => end.current?.scrollIntoView({ block: "end" }), [last]);
  if (messages.length === 0) return <p className="py-8 text-center text-sm text-text-muted">No messages yet.</p>;
  return (
    <div className="max-h-[28rem] space-y-2 overflow-y-auto rounded-md bg-surface-muted p-3" aria-live="polite">
      {messages.map((m) => (
        <div key={m.id} className={cn("flex", m.direction === "out" ? "justify-end" : "justify-start")}>
          <div className={cn("max-w-[80%] rounded-lg px-3 py-2 text-sm shadow-sm", m.direction === "out" ? "bg-lime/30 dark:bg-lime/20" : "bg-surface")}>
            {m.template_name && <p className="mb-0.5 text-xs font-medium text-text-muted">Template · {m.template_name}</p>}
            <p className="whitespace-pre-line break-words">{m.body}</p>
            <p className="mt-1 flex items-center justify-end gap-1 text-[11px] text-text-muted">
              {m.sent_by_name && <span>{m.sent_by_name} ·</span>}
              {formatDateTime(m.sent_at ?? m.created_at)} <StatusIcon m={m} />
            </p>
            {m.error && <p className="text-xs text-danger">{m.error}</p>}
          </div>
        </div>
      ))}
      <div ref={end} />
    </div>
  );
}

function fill(t: WaTemplate | undefined, params: string[]): string {
  if (!t?.body) return "";
  let i = 0;
  return t.body.replace(/\{\{\s*\w+\s*\}\}/g, (m) => params[i++] || m);
}

/** Free text inside the 24 h window; approved templates otherwise (with consent). */
export function Composer({ target, rules, defaults }: { target: { conversationId: string } | { leadId: string }; rules: SendRules; defaults?: string[] }) {
  const send = useSendMessage(target);
  const templates = useTemplates(true, rules.can_template);
  const [mode, setMode] = useState<"text" | "template">(rules.can_text ? "text" : "template");
  const [text, setText] = useState("");
  const [tplKey, setTplKey] = useState("");
  const [params, setParams] = useState<string[]>([]);
  const tpl = useMemo(() => templates.data?.find((t) => `${t.name}|${t.language}` === tplKey), [templates.data, tplKey]);
  const effective = rules.can_text ? mode : "template";

  const chooseTemplate = (key: string) => {
    setTplKey(key);
    const t = templates.data?.find((x) => `${x.name}|${x.language}` === key);
    setParams(Array.from({ length: t?.param_count ?? 0 }, (_, i) => defaults?.[i] ?? ""));
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (effective === "text") {
      if (!text.trim()) return;
      send.mutate({ text: text.trim(), params: [] }, { onSuccess: () => setText("") });
    } else if (tpl) {
      send.mutate({ template_name: tpl.name, language: tpl.language, params }, { onSuccess: () => setTplKey("") });
    }
  };

  if (!rules.can_text && !rules.can_template) {
    return <Alert tone="info">{rules.blocked_reason}</Alert>;
  }
  return (
    <form onSubmit={submit} className="space-y-3">
      {send.error && <Alert tone="danger">{leadError(send.error)}</Alert>}
      {send.data?.status === "failed" && <Alert tone="danger">Not sent: {send.data.error}</Alert>}
      {rules.blocked_reason && <p className="text-xs text-text-muted">{rules.blocked_reason}</p>}
      {rules.can_text && rules.can_template && (
        <div role="tablist" aria-label="Message type" className="inline-flex rounded-md border border-border p-0.5 text-xs font-medium">
          {(["text", "template"] as const).map((k) => (
            <button
              key={k}
              type="button"
              role="tab"
              aria-selected={mode === k}
              onClick={() => setMode(k)}
              className={cn("rounded px-2.5 py-1", mode === k ? "bg-obsidian text-cloud dark:bg-lime dark:text-obsidian" : "text-text-muted")}
            >
              {k === "text" ? "Message" : "Template"}
            </button>
          ))}
        </div>
      )}
      {effective === "text" ? (
        <div className="flex items-end gap-2">
          <Textarea
            aria-label="Message"
            rows={2}
            maxLength={4096}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                e.currentTarget.form?.requestSubmit();
              }
            }}
            placeholder="Type a reply (Enter to send, Shift+Enter for a new line)"
          />
          <Button type="submit" size="icon" aria-label="Send" disabled={send.isPending || !text.trim()}>
            <Send />
          </Button>
        </div>
      ) : templates.data && templates.data.length === 0 ? (
        <p className="text-sm text-text-muted">No approved templates yet. Create them in Meta’s WhatsApp Manager, then sync them under WhatsApp setup.</p>
      ) : (
        <div className="space-y-3">
          <Field label="Template">
            {(id) => (
              <Select id={id} value={tplKey} onChange={(e) => chooseTemplate(e.target.value)} required>
                <option value="">Choose an approved template</option>
                {templates.data?.map((t) => (
                  <option key={t.id} value={`${t.name}|${t.language}`}>
                    {t.name} ({t.language}, {t.category})
                  </option>
                ))}
              </Select>
            )}
          </Field>
          {params.map((p, i) => (
            <Field key={i} label={`Value {{${i + 1}}}`}>
              {(id) => <Input id={id} required maxLength={1000} value={p} onChange={(e) => setParams((xs) => xs.map((x, j) => (j === i ? e.target.value : x)))} />}
            </Field>
          ))}
          {tpl && <p className="whitespace-pre-line rounded-md border border-dashed border-border p-3 text-sm">{fill(tpl, params)}</p>}
          <div className="flex justify-end">
            <Button type="submit" disabled={send.isPending || !tpl}>
              <Send aria-hidden /> Send template
            </Button>
          </div>
        </div>
      )}
    </form>
  );
}
