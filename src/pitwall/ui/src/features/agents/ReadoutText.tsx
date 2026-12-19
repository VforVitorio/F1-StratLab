import type { Readout } from "../../lib/agents";

/** Render literal text and inline markers from the AGENTS view. */
export function ReadoutText({ value }: { value: Readout }) {
  if (typeof value === "string") return value;

  return value.map((segment, index) =>
    typeof segment === "string" ? segment : (
      <span
        key={index}
        className={segment.kind === "pill" ? "readout-pill" : "readout-flag"}
        style={{ backgroundColor: segment.bg, color: segment.fg }}
      >
        {segment.text}
      </span>
    ),
  );
}
