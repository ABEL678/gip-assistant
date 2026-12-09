import {
  Area,
  AreaChart,
  CartesianGrid,
  Legend,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts"
import { type StageProgress, toNumber } from "@/api/releaseStageApi"
import { formatIsoDate } from "@/api/rfiApi"

const SECTION_COLORS = [
  "#2563eb",
  "#16a34a",
  "#f59e0b",
  "#9333ea",
  "#dc2626",
  "#0891b2",
  "#ca8a04",
  "#4b5563",
]

interface BurnupPoint {
  dateLabel: string
  [sectionCode: string]: string | number | undefined
}

interface BurnupChartProps {
  progress: StageProgress[]
}

/**
 * Burn-up приёмки: стек по разделам ПП № 87 на снимках К4.
 *
 * Своих расчётов нет (план 5.3 §0 п. 3): точки — факты СОД
 * `accepted_norm_hours` по `section_code`, ось X — `received_at` снимка.
 * Прогноз приёмки — `ReferenceLine` по факту `forecast_acceptance_date`.
 */
export function BurnupChart({ progress }: BurnupChartProps) {
  const snapshots = progress
    .filter((item) => item.contract === "K4")
    .sort((a, b) => a.received_at.localeCompare(b.received_at))

  if (snapshots.length === 0) {
    return (
      <div className="py-8 text-center text-sm text-muted-foreground">
        Нет снимков К4 — burn-up появится после обновления из СОД.
      </div>
    )
  }

  const sectionCodes = Array.from(
    new Set(snapshots.flatMap((item) => item.burnup.map((b) => b.section_code))),
  )

  const points: BurnupPoint[] = snapshots.map((item) => {
    const point: BurnupPoint = {
      dateLabel: formatIsoDate(item.received_at.slice(0, 10)),
    }
    for (const section of item.burnup) {
      point[section.section_code] = toNumber(section.accepted_norm_hours)
    }
    return point
  })

  const forecastDate =
    [...snapshots]
      .reverse()
      .find((item) => item.forecast_acceptance_date)?.forecast_acceptance_date ??
    null
  const forecastLabel = forecastDate
    ? formatIsoDate(forecastDate.slice(0, 10))
    : null

  if (forecastLabel && !points.some((p) => p.dateLabel === forecastLabel)) {
    points.push({ dateLabel: forecastLabel })
  }

  return (
    <ResponsiveContainer width="100%" height={320}>
      <AreaChart data={points} margin={{ top: 8, right: 24, bottom: 8, left: 0 }}>
        <CartesianGrid strokeDasharray="3 3" vertical={false} />
        <XAxis dataKey="dateLabel" tick={{ fontSize: 12 }} />
        <YAxis
          width={56}
          tick={{ fontSize: 12 }}
          label={{
            value: "нормо-часы",
            angle: -90,
            position: "insideLeft",
            style: { fontSize: 12 },
          }}
        />
        <Tooltip />
        <Legend />
        {sectionCodes.map((code, index) => (
          <Area
            key={code}
            type="monotone"
            dataKey={code}
            name={code}
            stackId="sections"
            stroke={SECTION_COLORS[index % SECTION_COLORS.length]}
            fill={SECTION_COLORS[index % SECTION_COLORS.length]}
            fillOpacity={0.5}
            connectNulls
          />
        ))}
        {forecastLabel && (
          <ReferenceLine
            x={forecastLabel}
            stroke="#dc2626"
            strokeDasharray="4 4"
            label={{ value: "Прогноз приёмки", position: "insideTopRight", fontSize: 12 }}
          />
        )}
      </AreaChart>
    </ResponsiveContainer>
  )
}
