import { useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { Activity, ArrowUpRight, Menu, Sparkles, X } from "lucide-react";

interface NavbarProps {
  activeFunds?: number;
  maxNavDate?: string | null;
  apiOnline: boolean;
  onOpenAi: () => void;
}

const isLocalHost =
  typeof window !== "undefined" &&
  (window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1");

const TERMINAL_URL = import.meta.env.VITE_STREAMLIT_URL || (isLocalHost ? "http://localhost:8501" : "");

export function Navbar({ activeFunds, maxNavDate, apiOnline, onOpenAi }: NavbarProps) {
  const [menuOpen, setMenuOpen] = useState(false);

  return (
    <>
      <header className="bs-nav-shell" aria-label="Primary navigation">
        <a
          href="#hero"
          className="bs-nav-brand"
          style={{
            display: "inline-flex",
            alignItems: "center",
            gap: 7,
            textDecoration: "none",
            color: "var(--ink)",
            fontWeight: 700,
            fontSize: 16,
            letterSpacing: "-0.02em",
            minWidth: 0,
            flex: "0 1 auto",
            overflow: "hidden",
          }}
        >
          <span
            style={{
              width: 28,
              height: 28,
              borderRadius: 9,
              background: "linear-gradient(135deg, #2147b8 0%, #3b82f6 100%)",
              display: "inline-flex",
              alignItems: "center",
              justifyContent: "center",
              color: "#ffffff",
              fontWeight: 800,
              fontSize: 14,
              flexShrink: 0,
              boxShadow: "0 4px 12px rgba(33, 71, 184, 0.3)",
            }}
          >
            B
          </span>
          <span className="bs-brand-word" style={{ whiteSpace: "nowrap" }}>Bluestock</span>
          <span
            className="bs-pill font-mono-num bs-live-pill"
            style={{
              background: apiOnline ? "#e3f5f1" : "#fdf4e5",
              color: apiOnline ? "#0d826f" : "#b7791f",
              border: `1px solid ${apiOnline ? "#b7e4da" : "#f2d6a7"}`,
              fontSize: 11,
              padding: "3px 9px",
              whiteSpace: "nowrap",
              flexShrink: 0,
            }}
            title={maxNavDate ? `Latest NAV: ${maxNavDate}` : "Connecting to Bluestock backend"}
          >
            <Activity size={11} />
            {apiOnline && activeFunds ? `${activeFunds} live` : "Loading..."}
          </span>
        </a>

        <nav className="bs-nav-links">
          <a href="#explorer">Explorer</a>
          <a href="#compare">Compare</a>
          <a href="#intelligence">Clear Math</a>
          <a href="#portfolio">Optimizer</a>
          <a href="#sip-planner">SIP Solver</a>
          <a href="#frames">16 Frames</a>
        </nav>

        <div style={{ display: "inline-flex", alignItems: "center", gap: 6, flexShrink: 0 }}>
          <button
            type="button"
            onClick={onOpenAi}
            className="bs-btn-secondary bs-nav-ai-btn"
            aria-label="Open Bluestock AI"
            style={{
              padding: "7px 12px",
              fontSize: 12.5,
              background: "#eef3ff",
              borderColor: "#cbd9fa",
              color: "var(--cobalt)",
              whiteSpace: "nowrap",
            }}
          >
            <Sparkles size={13} />
            <span>Ask AI</span>
          </button>

          {TERMINAL_URL ? (
            <a
              href={TERMINAL_URL}
              target="_blank"
              rel="noreferrer"
              className="bs-btn-primary bs-nav-cta"
              style={{ padding: "8px 13px", fontSize: 13, whiteSpace: "nowrap" }}
            >
              <span className="bs-cta-full">16-Screen Terminal</span>
              <span className="bs-cta-short">Terminal</span>
              <ArrowUpRight size={14} />
            </a>
          ) : (
            <a
              href="#frames"
              className="bs-btn-primary bs-nav-cta"
              style={{ padding: "8px 13px", fontSize: 13, whiteSpace: "nowrap" }}
            >
              <span className="bs-cta-full">Explore 16 Screens</span>
              <span className="bs-cta-short">Frames</span>
              <ArrowUpRight size={14} />
            </a>
          )}

          <button
            type="button"
            onClick={() => setMenuOpen((o) => !o)}
            className="bs-nav-menu-toggle"
            aria-label={menuOpen ? "Close section menu" : "Open section menu"}
            aria-expanded={menuOpen}
          >
            {menuOpen ? <X size={16} /> : <Menu size={16} />}
          </button>
        </div>
      </header>

      <AnimatePresence>
        {menuOpen && (
          <motion.nav
            aria-label="Quick section menu"
            className="bs-mobile-drawer"
            initial={{ opacity: 0, y: -10 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -10 }}
            transition={{ duration: 0.16 }}
          >
            <a href="#explorer" onClick={() => setMenuOpen(false)}>Fund Explorer</a>
            <a href="#compare" onClick={() => setMenuOpen(false)}>Peer Comparator</a>
            <a href="#intelligence" onClick={() => setMenuOpen(false)}>Clear Math &amp; DQ</a>
            <a href="#portfolio" onClick={() => setMenuOpen(false)}>Portfolio Stress</a>
            <a href="#sip-planner" onClick={() => setMenuOpen(false)}>SIP Goal Solver</a>
            <a href="#frames" onClick={() => setMenuOpen(false)}>16 Live Frames</a>
          </motion.nav>
        )}
      </AnimatePresence>
    </>
  );
}
