import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import EdgeBadge from "../components/EdgeBadge.jsx";

export default function Recommendations() {
  const [recs, setRecs] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    api
      .recommendations(20)
      .then(setRecs)
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, []);

  return (
    <div className="page">
      <div className="page-header">
        <h1>Recommended Bets</h1>
        <p className="muted">
          Markets our EV engine thinks are mispriced right now, ranked by edge × confidence. See{" "}
          <code>backend/app/services/ev_engine.py</code> for the methodology.
        </p>
      </div>

      {loading && <p className="muted">Scanning markets...</p>}
      {error && <p className="error">{error}</p>}
      {!loading && recs.length === 0 && (
        <p className="muted">No positive-EV markets found right now — check back later.</p>
      )}

      <div className="rec-list">
        {recs.map((rec) => (
          <Link key={rec.market_id} to={`/markets/${rec.market_id}`} className="rec-card">
            <div className="rec-card-main">
              <h3>{rec.title}</h3>
              <p className="muted small">{rec.rationale}</p>
              <div className="rec-meta">
                <span>Market price: {(rec.market_prob * 100).toFixed(0)}%</span>
                <span>Fair estimate: {(rec.fair_prob * 100).toFixed(0)}%</span>
                <span>Model: {rec.estimator}</span>
              </div>
            </div>
            <EdgeBadge rec={rec} />
          </Link>
        ))}
      </div>
    </div>
  );
}
