import { useEffect, useRef, useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Bot, RotateCcw, Send, ShieldCheck, Sparkles, X } from "lucide-react";
import { shortenSchemeName } from "../api";
import type { AiAnswerResponse, FundSummary } from "../types";

export interface ChatTurn {
  id: string;
  role: "user" | "assistant";
  text?: string;
  answer?: AiAnswerResponse;
}

interface ResponsiveAiDrawerProps {
  open: boolean;
  onClose: () => void;
  onOpen: () => void;
  onClear: () => void;
  turns: ChatTurn[];
  thinking: boolean;
  onSend: (question: string) => void;
  selectedFund: FundSummary | null;
  horizon: number;
}

export function ResponsiveAiDrawer({
  open,
  onClose,
  onOpen,
  onClear,
  turns,
  thinking,
  onSend,
  selectedFund,
  horizon,
}: ResponsiveAiDrawerProps) {
  const [input, setInput] = useState("");
  const scrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (open && scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [turns, open, thinking]);

  const lastTurn = [...turns].reverse().find((t) => t.answer?.ai_engine)?.answer;
  const engineLabel =
    lastTurn?.ai_engine && lastTurn.ai_engine !== "bluestock-quant"
      ? `Gemini Live (${lastTurn.ai_engine})`
      : `Bluestock Quant · ${horizon}m lens`;

  const starterChips = [
    selectedFund
      ? `Why does ${shortenSchemeName(selectedFund.scheme_name, 24)} rank #${selectedFund.rank ?? "—"}?`
      : "Show top ranked funds right now",
    "How does my active portfolio perform in Crash stress?",
    "Calculate monthly SIP for ₹1 Cr in 12 years with 8% step-up",
    "Is the walk-forward ML model overfitting?",
  ];

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    const q = input.trim();
    if (!q || thinking) return;
    setInput("");
    onSend(q);
  };

  return (
    <>
      {!open && (
        <motion.button
          type="button"
          onClick={onOpen}
          initial={{ scale: 0.9, opacity: 0 }}
          animate={{ scale: 1, opacity: 1 }}
          whileHover={{ scale: 1.03 }}
          whileTap={{ scale: 0.97 }}
          className="bs-ai-fab"
          aria-label="Open Bluestock Responsive AI Copilot"
        >
          <Sparkles size={16} />
          <span>Bluestock AI</span>
        </motion.button>
      )}

      <AnimatePresence>
        {open && (
          <motion.div
            className="bs-ai-backdrop"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onClose}
          >
            <motion.aside
              role="dialog"
              aria-label="Bluestock Responsive AI Analyst"
              className="bs-ai-drawer"
              initial={{ opacity: 0, y: 24, x: 16 }}
              animate={{ opacity: 1, y: 0, x: 0 }}
              exit={{ opacity: 0, y: 24, x: 16 }}
              transition={{ duration: 0.22, ease: "easeOut" }}
              onClick={(e) => e.stopPropagation()}
            >
              {/* Drawer Header */}
              <div className="bs-ai-header">
                <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                  <span
                    style={{
                      width: 34,
                      height: 34,
                      borderRadius: 11,
                      background: "linear-gradient(135deg, #2147b8 0%, #3b82f6 100%)",
                      display: "inline-flex",
                      alignItems: "center",
                      justifyContent: "center",
                      color: "#ffffff",
                    }}
                  >
                    <Bot size={18} />
                  </span>
                  <div>
                    <div style={{ fontWeight: 700, fontSize: 15, color: "var(--ink)" }}>
                      Bluestock AI Analyst
                    </div>
                    <div style={{ fontSize: 11.5, color: "var(--muted)", display: "flex", alignItems: "center", gap: 5 }}>
                      <ShieldCheck size={12} color="#0d826f" />
                      <span>{engineLabel}</span>
                    </div>
                  </div>
                </div>
                <div style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                  {turns.length > 0 && (
                    <button
                      type="button"
                      onClick={onClear}
                      aria-label="Clear conversation"
                      style={{
                        height: 34,
                        padding: "0 10px",
                        borderRadius: 999,
                        border: "1px solid var(--rule)",
                        background: "#ffffff",
                        color: "var(--muted)",
                        fontSize: 11.5,
                        fontWeight: 600,
                        display: "inline-flex",
                        alignItems: "center",
                        gap: 4,
                        cursor: "pointer",
                      }}
                    >
                      <RotateCcw size={12} /> Clear
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={onClose}
                    aria-label="Close AI Analyst"
                    style={{
                      width: 34,
                      height: 34,
                      borderRadius: 999,
                      border: "1px solid var(--rule)",
                      background: "#ffffff",
                      color: "var(--ink)",
                      display: "inline-flex",
                      alignItems: "center",
                      justifyContent: "center",
                      cursor: "pointer",
                    }}
                  >
                    <X size={16} />
                  </button>
                </div>
              </div>

              {/* Quick Context Prompts */}
              <div className="bs-ai-chips">
                {starterChips.map((chip) => (
                  <button
                    key={chip}
                    type="button"
                    disabled={thinking}
                    onClick={() => onSend(chip)}
                    className="bs-ai-chip-btn"
                  >
                    {chip}
                  </button>
                ))}
              </div>

              {/* Conversation Stream */}
              <div ref={scrollRef} className="bs-ai-messages">
                {turns.length === 0 && (
                  <div className="bs-ai-empty">
                    <Sparkles size={20} color="#2147b8" style={{ marginBottom: 6 }} />
                    <div style={{ fontWeight: 700, marginBottom: 4 }}>
                      Ask any question about schemes, risks, or SIP math.
                    </div>
                    <div style={{ fontSize: 12.5, color: "var(--muted)", lineHeight: 1.55 }}>
                      Every figure separates verified Historical Facts, walk-forward Model Signals,
                      and Scenario Assumptions directly from your Bluestock engine.
                    </div>
                  </div>
                )}

                {turns.map((turn) =>
                  turn.role === "user" ? (
                    <div key={turn.id} className="bs-ai-user-bubble">
                      {turn.text}
                    </div>
                  ) : (
                    <div key={turn.id} className="bs-ai-assistant-card">
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 8, marginBottom: 6 }}>
                        <div style={{ fontWeight: 700, fontSize: 14.5, color: "var(--ink)" }}>
                          {turn.answer?.headline}
                        </div>
                        {turn.answer?.ai_engine && (
                          <span
                            className="font-mono-num"
                            style={{
                              fontSize: 10,
                              fontWeight: 700,
                              padding: "2px 6px",
                              borderRadius: 99,
                              flexShrink: 0,
                              background: turn.answer.ai_engine !== "bluestock-quant" ? "#e3f5f1" : "#eef3ff",
                              color: turn.answer.ai_engine !== "bluestock-quant" ? "#0d826f" : "#2147b8",
                            }}
                          >
                            {turn.answer.ai_engine !== "bluestock-quant" ? "Gemini Live" : "Quant Engine"}
                          </span>
                        )}
                      </div>
                      <p style={{ margin: "0 0 10px 0", fontSize: 13, lineHeight: 1.55, color: "#334155" }}>
                        {turn.answer?.summary}
                      </p>

                      {(turn.answer?.key_metrics ?? []).length > 0 && (
                        <div className="bs-ai-kpi-grid">
                          {turn.answer!.key_metrics.map((km) => (
                            <div key={km.label} className="bs-ai-kpi-tile">
                              <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 6 }}>
                                <span style={{ fontSize: 10.5, color: "var(--muted)", minWidth: 0, flex: "1 1 auto" }}>{km.label}</span>
                                <span
                                  style={{
                                    fontSize: 9.5,
                                    fontWeight: 700,
                                    padding: "1px 6px",
                                    borderRadius: 99,
                                    whiteSpace: "nowrap",
                                    flexShrink: 0,
                                    background:
                                      km.tag === "Fact"
                                        ? "#e3f5f1"
                                        : km.tag === "Signal"
                                        ? "#eef3ff"
                                        : "#fdf4e5",
                                    color:
                                      km.tag === "Fact"
                                        ? "#0d826f"
                                        : km.tag === "Signal"
                                        ? "#2147b8"
                                        : "#b7791f",
                                  }}
                                >
                                  {km.tag}
                                </span>
                              </div>
                              <div className="font-mono-num" style={{ fontSize: 13.5, fontWeight: 700, marginTop: 3 }}>
                                {km.value}
                              </div>
                            </div>
                          ))}
                        </div>
                      )}

                      {(turn.answer?.bullets ?? []).length > 0 && (
                        <ul style={{ margin: "10px 0 8px 0", paddingLeft: 18, fontSize: 12.5, lineHeight: 1.55, color: "#334155" }}>
                          {turn.answer!.bullets.map((b) => (
                            <li key={b} style={{ marginBottom: 3 }}>
                              {b}
                            </li>
                          ))}
                        </ul>
                      )}

                      <div style={{ fontSize: 11, color: "var(--muted)", borderTop: "1px dashed var(--rule)", paddingTop: 6 }}>
                        {turn.answer?.disclaimer}
                      </div>

                      {(turn.answer?.follow_ups ?? []).length > 0 && (
                        <div style={{ display: "flex", flexWrap: "wrap", gap: 6, marginTop: 8 }}>
                          {turn.answer!.follow_ups.map((fu) => (
                            <button
                              key={fu}
                              type="button"
                              onClick={() => onSend(fu)}
                              className="bs-ai-followup-btn"
                            >
                              {fu}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  )
                )}

                {thinking && (
                  <div className="bs-ai-assistant-card" style={{ color: "var(--muted)", fontSize: 13 }}>
                    Querying verified metrics &amp; scenarios...
                  </div>
                )}
              </div>

              {/* Sticky Bottom Prompt Form */}
              <form onSubmit={handleSubmit} className="bs-ai-input-bar">
                <input
                  id="ai-drawer-input"
                  name="aiQuestion"
                  type="text"
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  placeholder="Ask about fund rank, Crash risk, or SIP..."
                  aria-label="Ask Bluestock AI"
                  className="bs-input"
                  style={{ flex: 1 }}
                />
                <button
                  type="submit"
                  disabled={!input.trim() || thinking}
                  className="bs-btn-primary"
                  style={{ padding: "9px 14px" }}
                  aria-label="Send question"
                >
                  <Send size={15} />
                </button>
              </form>
            </motion.aside>
          </motion.div>
        )}
      </AnimatePresence>
    </>
  );
}
