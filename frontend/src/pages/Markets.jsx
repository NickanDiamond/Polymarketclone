import { useEffect, useState } from "react";
import { api } from "../api";
import MarketCard from "../components/MarketCard.jsx";

const CATEGORIES = ["all", "finance", "crypto", "tech", "sports", "weather", "business", "general"];

export default function Markets() {
  const [markets, setMarkets] = useState([]);
  const [category, setCategory] = useState("all");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    setLoading(true);
    api
      .markets(category === "all" ? {} : { category })
      .then(setMarkets)
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, [category]);

  return (
    <div className="page">
      <div className="page-header">
        <h1>Markets</h1>
        <div className="category-tabs">
          {CATEGORIES.map((c) => (
            <button
              key={c}
              className={c === category ? "tab active" : "tab"}
              onClick={() => setCategory(c)}
            >
              {c}
            </button>
          ))}
        </div>
      </div>

      {loading && <p className="muted">Loading markets...</p>}
      {error && <p className="error">{error}</p>}
      {!loading && !error && markets.length === 0 && (
        <p className="muted">No markets yet in this category.</p>
      )}

      <div className="market-grid">
        {markets.map((m) => (
          <MarketCard key={m.id} market={m} />
        ))}
      </div>
    </div>
  );
}
