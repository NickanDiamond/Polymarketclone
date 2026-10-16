import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { api } from "../api";
import BetForm from "../components/BetForm.jsx";
import { useAuth } from "../context/AuthContext.jsx";

export default function MarketDetail() {
  const { id } = useParams();
  const { user } = useAuth();
  const [market, setMarket] = useState(null);
  const [error, setError] = useState(null);
  const [resolving, setResolving] = useState(false);

  function load() {
    api.market(id).then(setMarket).catch((err) => setError(err.message));
  }

  useEffect(load, [id]);

  async function resolve(outcome) {
    setResolving(true);
    try {
      await api.resolveMarket(id, outcome);
      load();
    } catch (err) {
      setError(err.message);
    } finally {
      setResolving(false);
    }
  }

  if (error) return <p className="error">{error}</p>;
  if (!market) return <p className="muted">Loading...</p>;

  const yesPct = Math.round(market.implied_yes_prob * 100);

  return (
    <div className="page market-detail">
      <span className="chip">{market.category}</span>
      <h1>{market.title}</h1>
      <p className="muted">{market.description}</p>

      <div className="detail-grid">
        <div className="detail-main">
          <div className="prob-bar large">
            <div className="prob-bar-yes" style={{ width: `${yesPct}%` }} />
          </div>
          <div className="prob-row">
            <span className="prob-yes">YES {yesPct}%</span>
            <span className="prob-no">NO {100 - yesPct}%</span>
          </div>
          <div className="pool-stats">
            <div>
              <span className="muted small">YES pool</span>
              <strong>${market.yes_pool.toFixed(2)}</strong>
            </div>
            <div>
              <span className="muted small">NO pool</span>
              <strong>${market.no_pool.toFixed(2)}</strong>
            </div>
            <div>
              <span className="muted small">Status</span>
              <strong>{market.status}</strong>
            </div>
          </div>

          {market.status === "RESOLVED" && (
            <p className="resolved-banner">
              Resolved: <strong>{market.resolved_outcome}</strong>
            </p>
          )}

          {user?.is_admin && market.status !== "RESOLVED" && (
            <div className="admin-panel">
              <p className="muted small">Admin: resolve this market</p>
              <div className="admin-actions">
                <button className="btn-ghost" disabled={resolving} onClick={() => resolve("YES")}>
                  Resolve YES
                </button>
                <button className="btn-ghost" disabled={resolving} onClick={() => resolve("NO")}>
                  Resolve NO
                </button>
              </div>
            </div>
          )}
        </div>

        <div className="detail-side">
          <BetForm market={market} onPlaced={load} />
        </div>
      </div>
    </div>
  );
}
