import { useState } from "react";
import { api } from "../api";
import { useAuth } from "../context/AuthContext.jsx";

export default function BetForm({ market, onPlaced }) {
  const { user, refresh } = useAuth();
  const [side, setSide] = useState("YES");
  const [stake, setStake] = useState(10);
  const [error, setError] = useState(null);
  const [submitting, setSubmitting] = useState(false);

  if (!user) {
    return <p className="muted">Log in to place a bet.</p>;
  }

  if (market.status !== "OPEN") {
    return <p className="muted">This market is no longer accepting bets.</p>;
  }

  async function submit(e) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await api.placeBet({ market_id: market.id, side, stake: Number(stake) });
      await refresh();
      onPlaced?.();
    } catch (err) {
      setError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <form className="bet-form" onSubmit={submit}>
      <div className="side-toggle">
        <button
          type="button"
          className={side === "YES" ? "side-btn side-yes active" : "side-btn side-yes"}
          onClick={() => setSide("YES")}
        >
          YES
        </button>
        <button
          type="button"
          className={side === "NO" ? "side-btn side-no active" : "side-btn side-no"}
          onClick={() => setSide("NO")}
        >
          NO
        </button>
      </div>
      <label className="field">
        <span>Stake ($)</span>
        <input
          type="number"
          min="1"
          step="1"
          value={stake}
          onChange={(e) => setStake(e.target.value)}
        />
      </label>
      <p className="muted small">Balance: ${user.balance.toFixed(2)}</p>
      {error && <p className="error">{error}</p>}
      <button className="btn-primary full" type="submit" disabled={submitting}>
        {submitting ? "Placing bet..." : `Bet on ${side}`}
      </button>
    </form>
  );
}
