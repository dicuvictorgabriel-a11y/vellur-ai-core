import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { InlineNotification } from "@carbon/react";
import { Add, Attachment, Bot, Chat, Close, Copy, Edit, Menu, Save, Send, StopFilled, TrashCan } from "@carbon/icons-react";
import { api, streamChat, uploadAttachment } from "../api/client";
import type { Attachment as AttachmentInfo, ChatMessage, ConversationSummary } from "../api/types";
import { Lightbox } from "../components/Lightbox";
import { Markdown } from "../components/Markdown";
import { Pearl, useIdentity } from "../components/Pearl";
import { LoadError, Loading } from "../components/Ui";
import { setHandoff, takeHandoff } from "../handoff";
import { useAsync } from "../hooks";
import { navigate, type Route } from "../router";
import { assetUrl, dateTime, errorMessage, FILE_ACCEPT, timeAgo } from "../utils";

interface PendingAttachment extends AttachmentInfo {
  localName?: string;
}

const MODELS = [
  { id: "vellur-chat", label: "Chat", hint: "general" },
  { id: "vellur-coder", label: "Coder", hint: "coding" },
  { id: "vellur-max", label: "Max", hint: "hardest problems" },
  { id: "vellur-image", label: "Image", hint: "image generation" },
];

// Guards "New conversation" against double creation (React StrictMode runs effects twice in development).
let creating: Promise<number> | null = null;

function groupByRecency(list: ConversationSummary[]) {
  const now = Date.now() / 1000;
  const groups: Array<[string, ConversationSummary[]]> = [["Today", []], ["Previous 7 days", []], ["Earlier", []]];
  for (const c of list) {
    const age = now - Number(c.updated || 0);
    (age < 86400 ? groups[0][1] : age < 7 * 86400 ? groups[1][1] : groups[2][1]).push(c);
  }
  return groups.filter(([, items]) => items.length);
}

export function ChatView({ route }: { route: Route }) {
  const identity = useIdentity();
  const conversations = useAsync(() => api.conversations(), []);
  const [selected, setSelected] = useState<number | null>(route.param && route.param !== "new" ? Number(route.param) : null);
  const [detail, setDetail] = useState<{ id: number; title: string; model: string; messages: ChatMessage[] } | null>(null);
  const [learningProject, setLearningProject] = useState("");
  const [savingScope, setSavingScope] = useState(false);
  const [scopeSaved, setScopeSaved] = useState(false);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState("");
  const [draft, setDraft] = useState("");
  const [model, setModel] = useState("vellur-chat");
  const [pending, setPending] = useState<PendingAttachment[]>([]);
  const [streaming, setStreaming] = useState(false);
  const [streamText, setStreamText] = useState("");
  const [sendError, setSendError] = useState("");
  const [filter, setFilter] = useState("");
  const [renaming, setRenaming] = useState(false);
  const [titleDraft, setTitleDraft] = useState("");
  const [listOpen, setListOpen] = useState(false);
  const [taskOpen, setTaskOpen] = useState(false);
  const [zoom, setZoom] = useState<string | null>(null);
  const [copied, setCopied] = useState<number | null>(null);
  const fileRef = useRef<HTMLInputElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const list = conversations.data?.conversations ?? [];

  // "chat/new": create a conversation once, carry over text from Mission Control, then open it.
  useEffect(() => {
    if (route.param !== "new") return;
    const carried = takeHandoff("chat");
    if (!creating) creating = api.newConversation({ model: "vellur-chat" }).then((c) => c.id);
    let alive = true;
    creating
      .then((id) => {
        if (!alive) return;
        if (carried?.text) setDraft(carried.text);
        conversations.reload();
        setSelected(id);
        window.history.replaceState(null, "", `#/chat/${id}`);
      })
      .catch((reason) => alive && setSendError(errorMessage(reason)))
      .finally(() => {
        window.setTimeout(() => (creating = null), 0);
      });
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [route.param]);

  useEffect(() => {
    if (route.param && route.param !== "new") setSelected(Number(route.param));
  }, [route.param]);

  useEffect(() => {
    if (selected == null && list.length > 0 && route.param !== "new") setSelected(list[0].id);
  }, [selected, list, route.param]);

  const loadDetail = useCallback(async (id: number) => {
    setDetailLoading(true);
    setDetailError("");
    try {
      const data = await api.conversation(id);
      setDetail({ id: data.id, title: data.title, model: data.model, messages: data.messages ?? [] });
      setModel(data.model || "vellur-chat");
      setLearningProject(data.learning_project ?? data.effective_learning_project ?? "");
      setScopeSaved(false);
    } catch (reason) {
      setDetailError(errorMessage(reason));
      setDetail(null);
    } finally {
      setDetailLoading(false);
    }
  }, []);

  useEffect(() => {
    if (selected != null) void loadDetail(selected);
    else setDetail(null);
    setListOpen(false);
  }, [selected, loadDetail]);

  useEffect(() => {
    const node = scrollRef.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, [detail?.messages.length, streamText]);

  const visible = useMemo(() => {
    const q = filter.trim().toLowerCase();
    return q ? list.filter((item) => item.title.toLowerCase().includes(q)) : list;
  }, [list, filter]);

  const createConversation = async (seed = "") => {
    try {
      const created = await api.newConversation({ model: "vellur-chat" });
      conversations.reload();
      setSelected(created.id);
      if (seed) setDraft(seed);
      navigate(`chat/${created.id}`);
      window.setTimeout(() => inputRef.current?.focus(), 50);
    } catch (reason) {
      setSendError(errorMessage(reason));
    }
  };

  const removeConversation = async (conversation: ConversationSummary) => {
    if (!window.confirm(`Delete “${conversation.title}”? This removes its messages and attachments.`)) return;
    try {
      await api.deleteConversation(conversation.id);
      if (selected === conversation.id) setSelected(null);
      conversations.reload();
    } catch (reason) {
      setSendError(errorMessage(reason));
    }
  };

  const pickFiles = async (files: FileList | null) => {
    if (!files) return;
    for (const file of Array.from(files)) {
      try {
        const uploaded = await uploadAttachment(file);
        setPending((items) => [...items, { ...uploaded, localName: file.name }]);
      } catch (reason) {
        setSendError(errorMessage(reason));
      }
    }
    if (fileRef.current) fileRef.current.value = "";
  };

  const send = async () => {
    const text = draft.trim();
    if (!text || selected == null || streaming) return;
    setSendError("");
    setStreaming(true);
    setStreamText("");
    setDraft("");
    const optimistic: ChatMessage = {
      id: -Date.now(),
      conv_id: selected,
      role: "user",
      content: text,
      created: Date.now() / 1000,
      meta: { attachments: pending },
    };
    setDetail((current) => (current ? { ...current, messages: [...current.messages, optimistic] } : current));
    const attachments = pending.map((item) => item.id);
    setPending([]);
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      await streamChat(
        selected,
        { content: text, model, attachments },
        { onDelta: (delta) => setStreamText((value) => value + delta), onError: (message) => setSendError(message) },
        controller.signal,
      );
      await loadDetail(selected);
      conversations.reload();
    } catch (reason) {
      if (!controller.signal.aborted) setSendError(errorMessage(reason));
      await loadDetail(selected);
    } finally {
      abortRef.current = null;
      setStreaming(false);
      setStreamText("");
    }
  };

  const stop = () => {
    abortRef.current?.abort();
    setStreaming(false);
  };

  const rename = async () => {
    if (!detail || !titleDraft.trim()) return;
    try {
      await api.renameConversation(detail.id, titleDraft.trim());
      setDetail({ ...detail, title: titleDraft.trim() });
      setRenaming(false);
      conversations.reload();
    } catch (reason) {
      setSendError(errorMessage(reason));
    }
  };

  const copy = async (message: ChatMessage) => {
    try {
      await navigator.clipboard.writeText(message.content || "");
      setCopied(message.id);
      window.setTimeout(() => setCopied(null), 1500);
    } catch {
      /* clipboard unavailable */
    }
  };

  const side = (
    <aside className={`ch-side n-panel${listOpen ? " is-open" : ""}`} aria-label="Conversations">
      <div className="ch-side-head">
        <h1 className="ch-side-title">Chat</h1>
        <button type="button" className="n-btn is-primary is-sm" onClick={() => void createConversation()}>
          <Add size={16} /> New
        </button>
      </div>
      <input className="n-field ch-filter nova-filter" placeholder="Search conversations" value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Filter conversations" />
      {conversations.loading && !conversations.data ? <Loading label="Loading conversations" /> : null}
      {conversations.error ? <LoadError message={conversations.error} onRetry={conversations.reload} /> : null}
      <div className="nova-conv-list ch-list">
        {groupByRecency(visible).map(([label, items]) => (
          <div key={label} className="ch-group">
            <span className="ch-group-label">{label}</span>
            <ul>
              {items.map((c) => (
                <li key={c.id}>
                  <a href={`#/chat/${c.id}`} className={`nova-conv${selected === c.id ? " is-active" : ""}`} onClick={() => setSelected(c.id)}>
                    <span className="nova-conv-title">{c.title || `Conversation ${c.id}`}</span>
                    <span className="nova-conv-meta">{MODELS.find((m) => m.id === c.model)?.label || c.model} · {timeAgo(c.updated)}</span>
                  </a>
                  <button type="button" className="n-btn is-ghost is-icon is-sm ch-del" aria-label={`Delete ${c.title}`} onClick={() => void removeConversation(c)}>
                    <TrashCan size={14} />
                  </button>
                </li>
              ))}
            </ul>
          </div>
        ))}
        {!conversations.loading && visible.length === 0 ? <p className="n-empty-line">{filter ? "No conversation matches." : "No conversations yet."}</p> : null}
      </div>
    </aside>
  );

  return (
    <div className="ch">
      {side}
      {listOpen ? <div className="n-sheet-backdrop ch-backdrop" onClick={() => setListOpen(false)} /> : null}
      <section className="ch-main" aria-label="Conversation">
        {selected == null && route.param !== "new" ? (
          <div className="ch-welcome">
            {identity.seed ? <Pearl seed={identity.seed} className="ch-welcome-orb" /> : null}
            <span className="n-eyebrow">NOVA Chat</span>
            <h2>What are we working on?</h2>
            <p>Think an idea through here. When the shape is clear, turn the conversation into a request and NOVA builds it.</p>
            <button type="button" className="n-btn is-primary" onClick={() => void createConversation()}><Add size={16} /> New conversation</button>
            <div className="ch-suggest" aria-label="Conversation starters">
              {[
                "Review the last change and tell me what could break.",
                "Turn this rough idea into a clear build request.",
                "Explain how NOVA verifies a completed task.",
              ].map((seed) => (
                <button key={seed} type="button" className="ch-suggest-item" onClick={() => void createConversation(seed)}>
                  <span>{seed}</span>
                  <Chat size={15} aria-hidden="true" />
                </button>
              ))}
            </div>
          </div>
        ) : detailLoading && !detail ? (
          <Loading label="Loading messages" />
        ) : detailError ? (
          <LoadError message={detailError} onRetry={() => selected != null && void loadDetail(selected)} />
        ) : detail ? (
          <>
            <header className="ch-head">
              <button type="button" className="n-btn is-ghost is-icon ch-list-btn" onClick={() => setListOpen(true)} aria-label="Conversations">
                <Menu size={18} />
              </button>
              <div className="ch-title">
                {renaming ? (
                  <div className="ch-rename">
                    <input
                      id="chat-title"
                      className="n-field"
                      aria-label="Conversation title"
                      value={titleDraft}
                      maxLength={200}
                      autoFocus
                      onChange={(e) => setTitleDraft(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") void rename();
                        if (e.key === "Escape") setRenaming(false);
                      }}
                    />
                    <button type="button" className="n-btn is-icon is-sm" aria-label="Save title" onClick={() => void rename()}><Save size={16} /></button>
                  </div>
                ) : (
                  <h2>
                    <span>{detail.title}</span>
                    <button type="button" className="n-btn is-ghost is-icon is-sm" aria-label="Rename conversation" onClick={() => { setTitleDraft(detail.title); setRenaming(true); }}>
                      <Edit size={14} />
                    </button>
                  </h2>
                )}
                <small>{detail.messages.length} messages</small>
              </div>
              <button type="button" className="n-btn is-sm ch-totask" onClick={() => setTaskOpen(true)} disabled={!detail.messages.length}>
                <Bot size={16} /> <span>Create request</span>
              </button>
            </header>

            <details className="n-panel">
              <summary>Learning scope</summary>
              <form className="n-row" onSubmit={async (event) => {
                event.preventDefault();
                setSavingScope(true);
                try {
                  await api.setConversationScope(detail.id, learningProject.trim());
                  setScopeSaved(true);
                  setSendError("");
                } catch (reason) { setSendError(errorMessage(reason)); }
                finally { setSavingScope(false); }
              }}>
                <label>Repository (blank for workspace)
                  <input className="n-control" aria-label="Learning repository" value={learningProject}
                    disabled={streaming || savingScope} placeholder="owner/repository" maxLength={140}
                    onChange={(event) => { setLearningProject(event.target.value); setScopeSaved(false); }} />
                </label>
                <button className="n-btn is-sm" type="submit" disabled={streaming || savingScope}>Save scope</button>
                {scopeSaved ? <small role="status">Scope saved.</small> : null}
              </form>
            </details>
            <div className="ch-messages nova-messages" ref={scrollRef} aria-live="polite">
              <div className="ch-thread">
                {detail.messages.length === 0 && !streaming ? (
                  <p className="ch-empty">Ask anything. Paste an error, attach a file, or describe an idea to explore.</p>
                ) : null}
                {detail.messages.map((message) => (
                  <article key={message.id} className={`nova-message ch-msg is-${message.role}`}>
                    {message.role !== "user" ? (
                      <span className="nova-message-role ch-who">
                        {identity.seed ? <Pearl seed={identity.seed} className="ch-who-orb" /> : null}NOVA
                      </span>
                    ) : (
                      <span className="nova-message-role ch-sr">You</span>
                    )}
                    <div className="nova-message-text ch-text">
                      {message.role === "user" ? message.content : <Markdown text={message.content || ""} />}
                    </div>
                    {message.meta?.attachments?.length ? (
                      <div className="nova-attach-list ch-atts">
                        {message.meta.attachments.map((a) => {
                          const url = assetUrl(`/autopilot/api/attachments/${a.id}/content`);
                          const isImage = a.mime?.startsWith("image/") || /\.(png|jpe?g|gif|webp|avif|bmp)$/i.test(a.name || "");
                          return (
                            <a key={a.id} href={url} target="_blank" rel="noreferrer" className="nova-attachment n-chip" download={a.name || undefined}>
                              {isImage ? (
                                <img
                                  className="nova-attachment-thumb"
                                  src={url}
                                  alt={a.name || "Attachment"}
                                  onClick={(e) => {
                                    e.preventDefault();
                                    e.stopPropagation();
                                    setZoom(url);
                                  }}
                                />
                              ) : (
                                <Attachment size={14} />
                              )}
                              {a.name || a.id}
                            </a>
                          );
                        })}
                      </div>
                    ) : null}
                    {Array.isArray(message.meta?.images)
                      ? message.meta.images.map((image, index) => {
                          const url = assetUrl(image.url || (image.id ? `/autopilot/api/images/${image.id}/content` : ""));
                          return (
                            <img key={image.id || index} className="nova-message-image is-zoomable" src={url} alt={image.alt || "Generated image"} role="button" aria-label="View full size" onClick={() => setZoom(url)} />
                          );
                        })
                      : null}
                    <div className="nova-message-time ch-actions">
                      <time>{dateTime(message.created)}</time>
                      {message.role === "user" ? (
                        <button type="button" className="nova-message-action" onClick={() => { setDraft(message.content); inputRef.current?.focus(); }}>
                          Edit and resend
                        </button>
                      ) : (
                        <button type="button" className="nova-message-action" onClick={() => void copy(message)}>
                          <Copy size={12} /> {copied === message.id ? "Copied" : "Copy"}
                        </button>
                      )}
                    </div>
                  </article>
                ))}
                {streaming ? (
                  <article className="nova-message ch-msg is-assistant is-streaming">
                    <span className="nova-message-role ch-who">{identity.seed ? <Pearl seed={identity.seed} className="ch-who-orb" /> : null}NOVA</span>
                    <div className="nova-message-text ch-text">{streamText ? <Markdown text={streamText} /> : <span className="ch-typing"><i /><i /><i /></span>}</div>
                  </article>
                ) : null}
              </div>
            </div>

            <div className="ch-dock">
              {sendError ? <InlineNotification kind="error" lowContrast title="Message failed" subtitle={sendError} hideCloseButton /> : null}
              <div className="ch-composer n-panel">
                {pending.length ? (
                  <div className="ch-pending">
                    {pending.map((file) => (
                      <span key={file.id} className="n-chip">
                        <Attachment size={12} /> {file.localName || file.name}
                        <button type="button" aria-label={`Remove ${file.localName || file.name}`} onClick={() => setPending((items) => items.filter((i) => i.id !== file.id))}>
                          <Close size={12} />
                        </button>
                      </span>
                    ))}
                  </div>
                ) : null}
                <textarea
                  id="nova-chat-input"
                  ref={inputRef}
                  aria-label="Message"
                  rows={1}
                  placeholder="Ask NOVA, paste a stack trace, or attach a file…"
                  value={draft}
                  onChange={(e) => setDraft(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                      e.preventDefault();
                      void send();
                    }
                  }}
                />
                <div className="ch-composer-bar">
                  <input ref={fileRef} type="file" accept={FILE_ACCEPT} multiple hidden onChange={(e) => void pickFiles(e.target.files)} />
                  <button type="button" className="n-btn is-ghost is-icon is-sm" onClick={() => fileRef.current?.click()} aria-label="Attach">
                    <Attachment size={16} />
                  </button>
                  <label className="ch-model">
                    <span className="ch-sr">Model</span>
                    <select id="chat-model" value={model} onChange={(e) => setModel(e.target.value)} aria-label="Model">
                      {MODELS.map((m) => (
                        <option key={m.id} value={m.id}>{m.label} · {m.hint}</option>
                      ))}
                    </select>
                  </label>
                  {streaming ? (
                    <button type="button" className="n-btn is-danger is-sm ch-send" onClick={stop}><StopFilled size={16} /> Stop</button>
                  ) : (
                    <button type="button" className="n-btn is-primary is-sm ch-send" disabled={!draft.trim()} onClick={() => void send()}>
                      <Send size={16} /> Send
                    </button>
                  )}
                </div>
              </div>
            </div>
          </>
        ) : null}
      </section>
      {taskOpen && detail ? <ToTaskDialog title={detail.title} messages={detail.messages} onClose={() => setTaskOpen(false)} /> : null}
      {zoom ? <Lightbox url={zoom} onClose={() => setZoom(null)} /> : null}
    </div>
  );
}

/** Turn a conversation into an agent task: the owner picks which messages travel with it. */
function ToTaskDialog({ title, messages, onClose }: { title: string; messages: ChatMessage[]; onClose: () => void }) {
  const usable = messages.filter((m) => (m.content || "").trim()).slice(-20);
  const lastUser = [...usable].reverse().find((m) => m.role === "user");
  const [goal, setGoal] = useState(lastUser?.content?.slice(0, 2000) || "");
  const [picked, setPicked] = useState<Set<number>>(() => new Set(usable.slice(-6).map((m) => m.id)));
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  const toggle = (id: number) =>
    setPicked((cur) => {
      const next = new Set(cur);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  const build = () => {
    const context = usable
      .filter((m) => picked.has(m.id))
      .map((m) => `${m.role === "user" ? "Owner" : "NOVA"}: ${(m.content || "").trim().slice(0, 1500)}`)
      .join("\n\n");
    const text = context ? `${goal.trim()}\n\n---\nContext from the conversation “${title}”:\n\n${context}`.slice(0, 18000) : goal.trim();
    setHandoff("task", { text, source: `the conversation “${title}”` });
    navigate("desk/new");
  };
  return (
    <>
      <div className="n-sheet-backdrop" onClick={onClose} />
      <div className="ch-dialog n-panel" role="dialog" aria-modal="true" aria-label="Create request from conversation">
        <div className="ch-dialog-head">
          <strong>Create request from conversation</strong>
          <button type="button" className="n-btn is-ghost is-icon is-sm" onClick={onClose} aria-label="Close"><Close size={16} /></button>
        </div>
        <label className="ag-label" htmlFor="to-task-goal">What should NOVA do?</label>
        <textarea id="to-task-goal" className="n-field ch-dialog-goal" rows={4} value={goal} onChange={(e) => setGoal(e.target.value)} />
        <span className="ag-label">Context to include ({picked.size} of {usable.length} messages)</span>
        <ul className="ch-dialog-list">
          {usable.map((m) => (
            <li key={m.id}>
              <label>
                <input type="checkbox" checked={picked.has(m.id)} onChange={() => toggle(m.id)} />
                <b>{m.role === "user" ? "You" : "NOVA"}</b>
                <span>{(m.content || "").replace(/\s+/g, " ").slice(0, 160)}</span>
              </label>
            </li>
          ))}
        </ul>
        <div className="ch-dialog-foot">
          <button type="button" className="n-btn is-ghost" onClick={onClose}>Cancel</button>
          <button type="button" className="n-btn is-primary" disabled={!goal.trim()} onClick={build}><Bot size={16} /> Continue to request</button>
        </div>
      </div>
    </>
  );
}
