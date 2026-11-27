import { useState, type ReactNode } from "react";
import { motion } from "motion/react";
import { applyTheme, storedTheme, type ThemeChoice } from "./design/theme";
import { ARROW, direction } from "./numbers";

/** OPEN above; T-icker-TX below, only "icker" small. The OTX letters carry the brand. */
export function Wordmark() {
  return (
    <span className="wordmark" role="img" aria-label="Open TickerTX">
      <span aria-hidden="true" className="wordmark-open">Open</span>
      <span aria-hidden="true" className="wordmark-main">
        <span className="wordmark-hit">T</span>
        <small>icker</small>
        <span className="wordmark-hit">TX</span>
      </span>
    </span>
  );
}

/** A change in price or percent. Direction shows as colour, an arrow and the sign, never colour alone. */
export function Change({ value, format }: { value: number | null | undefined; format: (n: number) => string }) {
  if (value == null) return <span className="change change-flat">—</span>;
  const way = direction(value);
  return (
    <span className={`change change-${way}`}>
      {ARROW[way] && <span aria-hidden="true" className="change-arrow">{ARROW[way]} </span>}
      {format(value)}
    </span>
  );
}

const NEXT: Record<ThemeChoice, ThemeChoice> = { light: "dark", dark: "light" };
const LABEL: Record<ThemeChoice, string> = { light: "Light", dark: "Dark" };

export function ThemeToggle() {
  const [choice, setChoice] = useState<ThemeChoice>(storedTheme);
  return (
    <button
      type="button"
      className="btn btn-ghost theme-toggle"
      aria-label={`Theme: ${LABEL[choice]}. Switch to ${LABEL[NEXT[choice]]}`}
      onClick={() => {
        const next = NEXT[choice];
        applyTheme(next);
        setChoice(next);
      }}
    >
      {LABEL[choice]}
    </button>
  );
}

/** Empty, loading and error messages share one look. */
export function State({ kind, children }: { kind: "empty" | "loading" | "error"; children: React.ReactNode }) {
  return (
    <p className={`state state-${kind}`} role={kind === "error" ? "alert" : kind === "loading" ? "status" : undefined}>
      {children}
    </p>
  );
}

export type Tone = "deep" | "mid" | "ink" | "pop" | "well";

/** A bento block: one solid colour, as in the Kuda bento. The grid fades in once as it enters. */
export function Tile({ tone, className = "", children }: { tone: Tone; className?: string; children: ReactNode }) {
  return (
    <motion.section
      className={`tile tile-${tone} ${className}`}
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      transition={{ duration: 0.4, ease: [0.2, 0.8, 0.2, 1] }}
    >
      {children}
    </motion.section>
  );
}

