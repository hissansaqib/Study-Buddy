import { clampRingPercent, formatRingPercentLabel } from "../analyticsHelpers.ts";

export interface CircularProgressRingProps {
  percent: number;
  size?: number;
  strokeWidth?: number;
  color?: string;
  showPercentText?: boolean;
  ariaLabel?: string;
}

export function CircularProgressRing({
  percent,
  size = 44,
  strokeWidth,
  color = "#10b981",
  showPercentText = true,
  ariaLabel,
}: CircularProgressRingProps) {
  const clamped = clampRingPercent(percent);
  const resolvedStroke = strokeWidth ?? Math.max(3, Math.round(size * 0.1));
  const radius = Math.max(4, (size - resolvedStroke) / 2);
  const circumference = 2 * Math.PI * radius;
  const dashOffset = circumference * (1 - clamped / 100);
  const label = formatRingPercentLabel(clamped);

  return (
    <div
      className="circular-ring-wrap"
      role="img"
      aria-label={ariaLabel ?? `${label} mastery`}
    >
      {showPercentText && (
        <span className="circular-ring-value" data-size={size}>
          {label}
        </span>
      )}
      <svg
        className="circular-ring-svg"
        width={size}
        height={size}
        viewBox={`0 0 ${size} ${size}`}
        aria-hidden="true"
      >
        <circle
          className="circular-ring-track"
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          strokeWidth={resolvedStroke}
        />
        {clamped > 0 && (
          <circle
            className="circular-ring-progress"
            cx={size / 2}
            cy={size / 2}
            r={radius}
            fill="none"
            stroke={color}
            strokeWidth={resolvedStroke}
            strokeLinecap="round"
            strokeDasharray={circumference}
            strokeDashoffset={dashOffset}
            transform={`rotate(-90 ${size / 2} ${size / 2})`}
          />
        )}
      </svg>
    </div>
  );
}
