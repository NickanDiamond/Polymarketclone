import { Link, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext.jsx";

export default function Navbar() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();

  return (
    <header className="navbar">
      <Link to="/" className="brand">
        Edge
      </Link>
      <nav className="nav-links">
        <Link to="/">Markets</Link>
        <Link to="/recommendations">Recommended Bets</Link>
        {user && <Link to="/portfolio">Portfolio</Link>}
      </nav>
      <div className="nav-auth">
        {user ? (
          <>
            <span className="balance-pill">${user.balance.toFixed(2)}</span>
            <span className="username">{user.username}</span>
            <button
              className="btn-ghost"
              onClick={() => {
                logout();
                navigate("/");
              }}
            >
              Log out
            </button>
          </>
        ) : (
          <>
            <Link to="/login" className="btn-ghost">
              Log in
            </Link>
            <Link to="/register" className="btn-primary">
              Sign up
            </Link>
          </>
        )}
      </div>
    </header>
  );
}
