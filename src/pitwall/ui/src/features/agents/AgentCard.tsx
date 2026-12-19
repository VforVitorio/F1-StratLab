/** The shared card for sub-agent readouts and tooltips. */

import { useState } from "react";

import type { AgentCardView } from "../../lib/agents";
import { useScrollEdges } from "../../lib/useScrollEdges";
import { ReadoutText } from "./ReadoutText";
import { Tooltip, useTooltipTarget } from "./Tooltip";

export function AgentCard({
  title,
  card,
  slot,
  children,
}: {
  title: string;
  card: AgentCardView;
  /** Which console this is, as a `slot-*` class; the stylesheet owns the shape. */
  slot?: string;
  children?: React.ReactNode;
}) {
  const idle = card.status === "IDLE";
  // The whole card is the target, as in Qt. `null` suppresses the popup - not
  // the empty string Qt used, because a falsy value that is also a legitimate
  // rendering is the sentinel shape this repo keeps paying for.
  const tooltipId = `tip-${slot ?? title.toLowerCase()}`;
  const { anchor, props, hold } = useTooltipTarget(tooltipId, card.tooltip !== null);
  // State rather than a ref: the observer has to attach the first time the node
  // exists, and assigning a ref does not re-run an effect. `BestsPanel` learned
  // the same thing.
  const [body, setBody] = useState<HTMLElement | null>(null);
  const { edges, measure } = useScrollEdges(body);


  return (
    <section
      className={
        [
          "card",
          "agent-card",
          idle ? "is-idle" : "",
          slot ? `slot-${slot}` : "",
          // The hover affordance is gated on THIS, not on
          // `:has(.agent-tooltip)`. The popup is portaled to `document.body`,
          // so it is never a descendant of the card and that selector matched
          // nothing for as long as it existed (#1089). `ContingenciesCard`
          // already did it this way and the reason was written down in the
          // stylesheet beside it; it was never carried back to the six
          // consoles.
          card.tooltip ? "has-tooltip" : "",
        ]
          .filter(Boolean)
          .join(" ")
      }
      {...props}
    >
      <header className="agent-card-head">
        <span className="agent-glyph" style={{ color: card.glyph_colour }}>
          {card.glyph}
        </span>
        <span className="agent-title">{title}</span>
      </header>

      {card.tooltip && anchor ? (
        <Tooltip view={card.tooltip} anchor={anchor} id={tooltipId} hold={hold} />
      ) : null}

      {/* The card scrolls here, not on the card itself, so the card is not
          a scrolling ancestor of anything. Qt clips a card that overflows
          its cap - the migration README records the right column "clipped
          mid-card" - so the footprint matches and the content stays
          reachable. */}
      <div
        className={
          ["agent-card-body", edges.above ? "has-above" : "", edges.below ? "has-below" : ""]
            .filter(Boolean)
            .join(" ")
        }
        ref={setBody}
        onScroll={measure}
        // Keyboard-reachable for the same reason the pace grid's scroller is:
        // with the scrollbar hidden this is the only way a keyboard user reaches
        // the rest of the card at all.
        tabIndex={0}
        role="region"
        aria-label={`${title}, scrollable`}
      >
        <p className="agent-headline" style={{ color: card.headline_colour }}>
          <ReadoutText value={card.headline} />
        </p>

        {card.lines.map((line, index) => (
          <p key={index} className="agent-line" style={{ color: line.colour }}>
            <ReadoutText value={line.text} />
          </p>
        ))}

        {/* Chart focus should not open the card's separate reasoning popup. */}
        {children ? (
          <div className="agent-chart" onFocus={(event) => event.stopPropagation()}>
            {children}
          </div>
        ) : null}
      </div>
    </section>
  );
}
