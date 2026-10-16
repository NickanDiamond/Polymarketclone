import { Link } from "react-router-dom";

export default function MarketCard({ market }) {
  const yesPct = Math.round(market.implied_yes_prob * 100);
  const noPct = 100 - yesPct;

  return (
    <Link to={`/markets/${market.id}`} className="market-card">
      <div className="market-card-top">
        <span className="chip">{market.category}</span>
        {market.status !== "OPEN" && <span className="chip chip-muted">{market.status}</span>}
      </div>
      <h3>{market.title}</h3>
      <div className="prob-bar">
        <div className="prob-bar-yes" style={{ width: `${yesPct}%` }} />
      </div>
      <div className="prob-row">
        <span className="prob-yes">YES {yesPct}%</span>
        <span className="prob-no">NO {noPct}%</span>
      </div>
      <div className="market-card-footer">
        ${market.yes_pool.toFixed(0)} / ${market.no_pool.toFixed(0)} pooled
      </div>
    </Link>
  );
}
