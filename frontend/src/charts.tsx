/** Small charts in plain SVG and HTML. Each has a hover reading and a text form. */

interface Point {
  key: string;
  label: string;
  value: number;
}

function Hidden({ caption, points }: { caption: string; points: Point[] }) {
  return (
    <div className="sr-only">
      <table>
        <caption>{caption}</caption>
        <tbody>
          {points.map((p) => (
            <tr key={p.key}>
              <th>{p.label}</th>
              <td>{p.value}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function AreaChart({ caption, points }: { caption: string; points: Point[] }) {
  const width = 640;
  const base = 170;
  const peak = Math.max(1, ...points.map((p) => p.value));
  const step = (width - 40) / Math.max(1, points.length - 1);
  const at = points.map((p, i) => ({ ...p, x: 20 + i * step, y: base - (p.value / peak) * 140 }));
  // Level control points: the curve is smooth and never dips below a value it joins.
  const line = at
    .map((p, i) => {
      if (!i) return `M${p.x},${p.y}`;
      const from = at[i - 1];
      return `C${from.x + step / 2},${from.y} ${p.x - step / 2},${p.y} ${p.x},${p.y}`;
    })
    .join(" ");
  return (
    <>
      <svg className="area" viewBox={`0 0 ${width} 195`} aria-hidden="true">
        <defs>
          <linearGradient id="area-fill" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0" stopColor="#8b5cf6" stopOpacity="0.45" />
            <stop offset="1" stopColor="#8b5cf6" stopOpacity="0" />
          </linearGradient>
        </defs>
        {[30, 100, base].map((y) => (
          <line key={y} className="grid" x1="0" x2={width} y1={y} y2={y} />
        ))}
        {at.length > 1 && (
          <path d={`${line} L${at[at.length - 1].x},${base} L${at[0].x},${base} Z`} fill="url(#area-fill)" />
        )}
        <path className="line" d={line} />
        {at.map((p) => (
          <g key={p.key}>
            <title>{`${p.label}: ${p.value}`}</title>
            <circle className="hit" cx={p.x} cy={p.y} r="18" />
            <circle className="dot" cx={p.x} cy={p.y} r="5" />
            <text className="value" x={p.x} y={p.y - 12}>
              {p.value}
            </text>
            <text x={p.x} y="190">
              {p.label}
            </text>
          </g>
        ))}
      </svg>
      <Hidden caption={caption} points={points} />
    </>
  );
}

export function Bars(props: {
  caption: string;
  points: Point[];
  format: (value: number) => string;
}) {
  const peak = Math.max(1, ...props.points.map((p) => p.value));
  return (
    <>
      <div className="months" aria-hidden="true">
        {props.points.map((p) => (
          <div key={p.key} className="month" title={`${p.label}: ${props.format(p.value)}`}>
            <b>{p.value ? props.format(p.value) : ""}</b>
            <i style={{ height: `${Math.max(0, p.value / peak) * 78}%` }} />
          </div>
        ))}
      </div>
      <div className="month-names" aria-hidden="true">
        {props.points.map((p) => (
          <span key={p.key}>{p.label}</span>
        ))}
      </div>
      <Hidden caption={props.caption} points={props.points} />
    </>
  );
}

/** Checked against the dark surface with the palette validator; assigned in this order. */
const HUES = ["#8b5cf6", "#0ea56f", "#d97706", "#3b82f6"];

export function Donut(props: { parts: Point[]; format: (value: number) => string }) {
  // Beyond the four checked hues, the rest is one slice.
  const sorted = [...props.parts].filter((p) => p.value > 0).sort((a, b) => b.value - a.value);
  const parts =
    sorted.length > HUES.length
      ? [
          ...sorted.slice(0, HUES.length - 1),
          {
            key: "other",
            label: "Other",
            value: sorted.slice(HUES.length - 1).reduce((sum, p) => sum + p.value, 0),
          },
        ]
      : sorted;
  const total = parts.reduce((sum, p) => sum + p.value, 0);
  let before = 0;
  return (
    <div className="donut">
      <svg viewBox="0 0 42 42" aria-hidden="true">
        {parts.map((p, i) => {
          // A circle of radius 15.915 has a circumference of 100, so shares are lengths.
          const share = (p.value / total) * 100;
          const start = before;
          before += share;
          const length = Math.max(0.1, share - (parts.length > 1 ? 0.8 : 0));
          return (
            <circle
              key={p.key}
              cx="21"
              cy="21"
              r="15.915"
              stroke={HUES[i]}
              strokeDasharray={`${length} ${100 - length}`} // the pattern repeats once per turn
              strokeDashoffset={25 - start}
            >
              <title>{`${p.label}: ${props.format(p.value)}`}</title>
            </circle>
          );
        })}
      </svg>
      <ul>
        {parts.map((p, i) => (
          <li key={p.key} className="row">
            <span>
              <span className="key" style={{ background: HUES[i] }} aria-hidden="true" />
              {p.label}
            </span>
            <span>
              {props.format(p.value)} <small>{Math.round((p.value / total) * 100)}%</small>
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}
