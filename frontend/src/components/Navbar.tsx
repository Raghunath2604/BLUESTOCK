import { ArrowUpRight, Activity } from "lucide-react";

interface NavbarProps {
  activeFunds?: number;
  maxNavDate?: string | null;
  apiOnline: boolean;
}

export function Navbar({ activeFunds, maxNavDate, apiOnline }: NavbarProps) {
  return (
    <header className="bs-nav-shell" aria-label="Primary navigation">
      <a
        href="#hero"
        style={{
          display: "inline-flex",
          alignItems: "center",
          gap: 9,
          textDecoration: "none",
          color: "var(--ink)",
          fontWeight: 700,
          fontSize: 16,
          letterSpacing: "-0.02em",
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
            boxShadow: "0 4px 12px rgba(33, 71, 184, 0.3)",
          }}
        >
          B
        </span>
        <span>Bluestock</span>
        <span
          className="bs-pill font-mono-num bs-live-pill"
          style={{
            background: apiOnline ? "#e3f5f1" : "#fdf4e5",
            color: apiOnline ? "#0d826f" : "#b7791f",
            border: `1px solid ${apiOnline ? "#b7e4da" : "#f2d6a7"}`,
            fontSize: 11,
            padding: "3px 9px",
            whiteSpace: "nowrap",
          }}
          title={maxNavDate ? `Latest NAV: ${maxNavDate}` : "Connecting to live FastAPI backend"}
        >
          <Activity size={11} />
          {apiOnline && activeFunds ? `${activeFunds} live` : "Connecting..."}
        </span>
      </a>

      <nav className="bs-nav-links">
        <a href="#explorer">Fund Explorer</a>
        <a href="#intelligence">Clear Math</a>
        <a href="#portfolio">Optimizer &amp; Stress</a>
        <a href="#sip-planner">SIP Planner</a>
        <a href="#frames">16 Frames</a>
      </nav>

      <a
        href="http://localhost:8501"
        target="_blank"
        rel="noreferrer"
        className="bs-btn-primary bs-nav-cta"
        style={{ padding: "8px 14px", fontSize: 13, whiteSpace: "nowrap" }}
      >
        <span className="bs-cta-full">16-Screen Terminal</span>
        <span className="bs-cta-short">Terminal</span>
        <ArrowUpRight size={15} />
      </a>
    </header>
  );
}
