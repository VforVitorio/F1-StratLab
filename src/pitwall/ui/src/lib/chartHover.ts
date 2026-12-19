/**
 * Where the reader is inspecting a chart's x axis.
 *
 * One hook for all four ECharts surfaces on both windows. Every chart here is
 * read with a VERTICAL cut - six lanes at one distance, twenty cars at one lap,
 * a prediction against an actual at one lap - so the only quantity a readout
 * needs is the position on the x axis, and the pixel to put a
 * cursor at.
 *
 * **Why this is not an ECharts `tooltip` with an `axisPointer`.** That is the
 * mechanism #999 proposed and it does not survive this window. `useEChart`
 * pushes every option with `notMerge: true`, which rebuilds the components, and
 * the tooltip goes with them. Measured on the real host with the pointer
 * PARKED: visible on 0 of 25 samples while the app pushed, 25 of 25 with
 * `setOption` frozen mid-session, 0 of 25 with it restored. It is re-created on
 * `mousemove` and destroyed by the next push, so it exists only while the mouse
 * is physically moving - and a reader parks the pointer to read a number.
 *
 * A moving-pointer probe sees it 14 times out of 14 and passes the broken
 * design, which is why the guards park.
 *
 * `alwaysShowContent` plus a re-dispatched `showTip` after every push does
 * reach 25 of 25, at the price of tracking the hovered index in our own state
 * and firing an action five times a second on the data path. That is the whole
 * of the hover state, owned here, with ECharts drawing the box - so the box may
 * as well be ours and land where each panel wants it.
 */

import {
  useCallback,
  useEffect,
  useState,
  type ComponentProps,
  type KeyboardEvent,
  type PointerEvent,
  type RefObject,
} from "react";
import type * as echarts from "echarts";

/** The current pointer or keyboard reading on one chart's x axis. */
export interface ChartHover {
  /** The selected x axis value, in that axis's own units. */
  dataX: number;
  /** Where that sits on the host element, in px from its left edge. */
  pixelX: number;
  /**
   * The host's own width, so a readout can decide which side of the cursor to
   * open on when the position is measured or projected.
   */
  hostWidth: number;
  /** Only keyboard readings should be announced. */
  keyboard: boolean;
}

type Domain = readonly [number, number];

interface ChartHoverOptions {
  label: string;
  unit: "lap" | "metre";
  resetKey?: string | number;
  /** A sampled span inside the pointer domain. Null disables keyboard inspection. */
  keyboardDomain?: Domain | null;
}

type HoverState = ChartHover & { resetKey?: ChartHoverOptions["resetKey"] };

type ChartHoverProps = Pick<
  ComponentProps<"div">,
  | "role"
  | "tabIndex"
  | "aria-label"
  | "aria-description"
  | "onKeyDown"
  | "onBlur"
  | "onPointerMove"
  | "onPointerLeave"
>;

function keyboardPosition(instance: echarts.ECharts, dataX: number) {
  const pixelX = instance.convertToPixel({ xAxisIndex: 0 }, dataX);
  return typeof pixelX === "number" && Number.isFinite(pixelX)
    ? { pixelX, hostWidth: instance.getWidth() }
    : null;
}

/**
 * Inspect a chart's x axis using the pointer or keyboard.
 *
 * `domain` is the axis's locked `[min, max]`, and it is what keeps the readout
 * out of the axis gutter: `convertFromPixel` answers happily for a pixel
 * outside the grid, so the value it returns there is out of domain rather than
 * absent. Comparing against the range the caller locked is the guard, and it
 * costs nothing because the caller already owns both numbers. A null domain
 * means the chart has no range yet, so there is nothing to hover.
 *
 * Deliberately NOT `containPixel`: on the six-grid trace stack the label rows
 * and the gaps between lanes are outside every grid, so containment on the
 * pointer's own y would drop the cursor five times on the way down a panel that
 * exists to be read with ONE cut. The cut is horizontal; y is not part of it.
 *
 * The returned handlers go on the same element as the chart's ref. The state
 * lives here, in the chart's own component, so it dies with the unmount - a
 * DATA tab switch disposes the instance and creates a new one, and hover state
 * lifted any higher would outlive it and paint a stale readout onto a fresh
 * chart.
 */
export function useChartHover(
  chart: RefObject<echarts.ECharts | null>,
  domain: Domain | null,
  { label, unit, resetKey, keyboardDomain = domain }: ChartHoverOptions,
): [ChartHover | null, ChartHoverProps] {
  const [hover, setHover] = useState<HoverState | null>(null);
  const keyboardEnabled =
    keyboardDomain !== null &&
    Number.isFinite(keyboardDomain[0]) &&
    Number.isFinite(keyboardDomain[1]) &&
    keyboardDomain[0] <= keyboardDomain[1];
  const invalid = hover?.keyboard && (
    !keyboardEnabled || hover.resetKey !== resetKey ||
    hover.dataX < keyboardDomain[0] || hover.dataX > keyboardDomain[1]
  );
  if (invalid) setHover(null);
  const keyboardX = hover?.keyboard && !invalid ? hover.dataX : null;

  useEffect(() => {
    const instance = chart.current;
    if (!instance || keyboardX === null) return;

    // useEChart pushes options and handles resizing outside the React render.
    // Reproject once each chart redraw has applied its current axis and size.
    const updatePosition = () => {
      const position = keyboardPosition(instance, keyboardX);
      if (!position) return;
      setHover((current) => {
        if (!current?.keyboard || current.dataX !== keyboardX || current.resetKey !== resetKey) {
          return current;
        }
        if (current.pixelX === position.pixelX && current.hostWidth === position.hostWidth) {
          return current;
        }
        return { ...current, ...position };
      });
    };
    instance.on("rendered", updatePosition);
    updatePosition();
    return () => {
      instance.off("rendered", updatePosition);
    };
  }, [chart, keyboardX, resetKey]);

  const clearKeyboard = () => setHover((current) => current?.keyboard ? null : current);

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    if (event.key === "Escape" && keyboardX !== null) {
      event.preventDefault();
      clearKeyboard();
      return;
    }
    const instance = chart.current;
    if (!instance || !keyboardEnabled) return;

    const [min, max] = keyboardDomain;
    const step = unit === "metre" && event.shiftKey ? 100 : 1;
    let dataX: number;
    switch (event.key) {
      case "Home":
        dataX = min;
        break;
      case "End":
        dataX = max;
        break;
      case "ArrowLeft":
        dataX = keyboardX === null ? max : Math.max(min, keyboardX - step);
        break;
      case "ArrowRight":
        dataX = keyboardX === null ? min : Math.min(max, keyboardX + step);
        break;
      default:
        return;
    }
    event.preventDefault();
    if (dataX === keyboardX) return;
    const position = keyboardPosition(instance, dataX);
    if (position) setHover({ ...position, dataX, keyboard: true, resetKey });
  };

  const onPointerMove = useCallback(
    (event: PointerEvent<HTMLDivElement>) => {
      const instance = chart.current;
      if (!instance || !domain) {
        setHover(null);
        return;
      }
      const box = event.currentTarget.getBoundingClientRect();
      const pixelX = event.clientX - box.left;
      const converted = instance.convertFromPixel({ gridIndex: 0 }, [
        pixelX,
        event.clientY - box.top,
      ]);
      const dataX = Array.isArray(converted) ? converted[0] : null;
      if (dataX === null || !Number.isFinite(dataX) || dataX < domain[0] || dataX > domain[1]) {
        setHover(null);
        return;
      }
      setHover({ dataX, pixelX, hostWidth: box.width, keyboard: false });
    },
    // `domain` is a tuple rebuilt per render by most callers, so it is spread
    // into the dependency list by value. Depending on the array identity would
    // rebuild the handler on every tick.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [chart, domain?.[0], domain?.[1]],
  );

  const onPointerLeave = useCallback(() => {
    setHover((current) => current?.keyboard ? current : null);
  }, []);

  const stepInstructions = unit === "metre" ? "1 metre, or 100 metres with Shift" : "1 lap";
  return [
    invalid ? null : hover,
    {
      // Scope screen-reader application mode to the plot's arrow interaction.
      role: "application",
      tabIndex: keyboardEnabled ? 0 : -1,
      "aria-label": label,
      "aria-description": keyboardEnabled
        ? `Use Left and Right to move ${stepInstructions}. Home and End go to the first and last readings. Escape clears the reading.`
        : undefined,
      onKeyDown,
      onBlur: clearKeyboard,
      onPointerMove,
      onPointerLeave,
    },
  ];
}
