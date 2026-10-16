import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../context/AuthContext.jsx";

const STATUS_LABEL = { OPEN: "Pending", WON: "Won", LOST: "Lost" };

export default function Portfolio() {
  const { user } = useAuth();
  const [bets, setBets] = useState([]);
  const [error, setError] = useState(null);

  useEffect(() => {
    api.myBets().then(setBets).catch((err) => setError(err.message));
  }, []);

  return (
    <div className="page">
      <h1>Your Portfolio</h1>
      <p className="muted">
        Balance: <strong>${user.balance.toFixed(2)}</strong>
      </p>
      {error && <p className="error">{error}</p>}

      <table className="bet-table">
        <thead>
          <tr>
            <th>Market</th>
            <th>Side</th>
            <th>Stake</th>
            <th>Price</th>
            <th>Status</th>
            <th>Payout</th>
          </tr>
        </thead>
        <tbody>
          {bets.map((b) => (
            <tr key={b.id}>
              <td>
                <Link to={`/markets/${b.market_id}`}>Market #{b.market_id}</Link>
              </td>
              <td className={b.side === "YES" ? "prob-yes" : "prob-no"}>{b.side}</td>
              <td>${b.stake.toFixed(2)}</td>
              <td>{(b.price_at_bet * 100).toFixed(0)}%</td>
              <td>
                <span className={`status-pill status-${b.status.toLowerCase()}`}>
                  {STATUS_LABEL[b.status]}
                </span>
              </td>
              <td>{b.payout != null ? `$${b.payout.toFixed(2)}` : "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {bets.length === 0 && <p className="muted">No bets placed yet — go find some markets.</p>}
    </div>
  );
}
