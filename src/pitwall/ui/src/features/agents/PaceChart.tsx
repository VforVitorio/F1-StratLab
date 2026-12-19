/**
 * Predicted lap time against actual, with the P10-P90 credible band.
 *
 * 1:1 with `pace_chart.py`: solid blue actual, dashed purple predicted,
 * translucent purple band. What may be plotted was decided host side:
 * the 30-200 s sanity window, and three independent series so a lap that
 * has an actual but no prediction does not drag the dashed line to zero.
 *
 * The band is ECharts' stacked-area idiom: an invisible line at P10 and
 * a filled one carrying the height to P90. `stack` needs the height, not
 * the absolute value, which is the one place this file does arithmetic.
 */

import { useMemo } from "react";
import type { EChartsOption } from "echarts";
import type { PaceSeries } from "../../lib/agents";
import { useEChart } from "../../lib/chart";
import { useChartHover } from "../../lib/chartHover";
import { ChartReadout, at } from "./ChartReadout";
import { CHART_BASE, currentLapMark, lapAxis } from "./useEChart";

export function PaceChart({ series, resetKey, inactive }: {
  series: PaceSeries;
  resetKey: string;
  inactive: boolean;
}) {
  const { prediction_lap: predictionLap, current_lap: currentLap } = series;
  const stale = predictionLap != null && (inactive || (currentLap != null && predictionLap < currentLap));
  const historicalLabel = stale ? `Historical prediction to L${predictionLap}` : "";

  const option = useMemo<EChartsOption>(
    () => ({
      ...CHART_BASE,
      graphic: stale
        ? [
            {
              type: "text",
              right: 4,
              top: 2,
              silent: true,
              style: {
                text: historicalLabel,
                fill: series.cursor_colour,
                font: "10px sans-serif",
              },
            },
          ]
        : [],
      // The tyre chart's lap axis, borrowed. Two charts of the same quantity
      // side by side used to autorange independently, so lap 23 sat at 95%
      // of this plot and 47% of its neighbour. That is a comparison a reader
      // cannot make, on the one screen where they are meant to make it.
      xAxis: lapAxis(series.x_range),
      series: [
        {
          type: "line",
          name: "p10",
          stack: "band",
          data: series.band.map(([lap, low]) => [lap, low]),
          lineStyle: { opacity: 0 },
          itemStyle: { opacity: 0 },
          symbol: "none",
          silent: true,
        },
        {
          type: "line",
          name: "band",
          stack: "band",
          data: series.band.map(([lap, low, high]) => [lap, high - low]),
          lineStyle: { opacity: 0 },
          areaStyle: { color: series.band_colour, opacity: stale ? 0.07 : 0.2 },
          symbol: "none",
          silent: true,
        },
        {
          type: "line",
          name: "predicted",
          data: series.pred,
          lineStyle: {
            color: series.pred_colour,
            width: 2,
            type: "dashed",
            opacity: stale ? 0.35 : 1,
          },
          itemStyle: { color: series.pred_colour, opacity: stale ? 0.35 : 1 },
          symbol: "none",
        },
        {
          type: "line",
          name: "actual",
          data: series.actual,
          lineStyle: { color: series.actual_colour, width: 2 },
          itemStyle: { color: series.actual_colour },
          symbol: "none",
          markLine: currentLapMark(series.current_lap, series.cursor_colour),
        },
      ],
    }),
    [series, stale, historicalLabel],
  );

  const [ref, instance] = useEChart(option);
  const hasData = series.actual.length > 0 || series.pred.length > 0 || series.band.length > 0;
  const [hover, hoverProps] = useChartHover(instance, series.x_range, {
    label: "Pace prediction",
    unit: "lap",
    resetKey,
    keyboardDomain: hasData && series.x_range
      ? [Math.ceil(series.x_range[0]), Math.floor(series.x_range[1])]
      : null,
  });
  const lap = hover === null ? null : Math.round(hover.dataX);
  const band = lap === null ? undefined : series.band.find(([at]) => at === lap);

  return (
    <div className="chart-hover">
      <div
        className="chart"
        ref={ref}
        {...hoverProps}
        aria-description={[historicalLabel, hoverProps["aria-description"]].filter(Boolean).join(". ")}
      />
      {hover !== null ? (
        <div className="chart-hover-cursor" style={{ left: hover.pixelX }} />
      ) : null}
      <ChartReadout
        hover={hover}
        lap={lap}
        rows={lap === null ? [] : [
          { label: "actual", value: at(series.actual, lap), colour: series.actual_colour },
          { label: "pred", value: at(series.pred, lap), colour: series.pred_colour },
          {
            label: "P10-P90",
            value: band ? `${band[1].toFixed(1)}-${band[2].toFixed(1)}` : null,
            colour: series.band_colour,
          },
        ]}
      />
    </div>
  );
}
