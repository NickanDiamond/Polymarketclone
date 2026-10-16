export default function EdgeBadge({ rec }) {
  const evPct = (rec.expected_value_per_dollar * 100).toFixed(1);
  const confPct = Math.round(rec.confidence * 100);

  return (
    <div className={`edge-badge edge-${rec.suggested_side.toLowerCase()}`}>
      <div className="edge-badge-side">Back {rec.suggested_side}</div>
      <div className="edge-badge-ev">+{evPct}% EV / $1</div>
      <div className="edge-badge-conf">{confPct}% confidence</div>
    </div>
  );
}
