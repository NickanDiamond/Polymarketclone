import { Navigate, Route, Routes } from "react-router-dom";
import Navbar from "./components/Navbar.jsx";
import { useAuth } from "./context/AuthContext.jsx";
import Login from "./pages/Login.jsx";
import MarketDetail from "./pages/MarketDetail.jsx";
import Markets from "./pages/Markets.jsx";
import Portfolio from "./pages/Portfolio.jsx";
import Recommendations from "./pages/Recommendations.jsx";
import Register from "./pages/Register.jsx";

function RequireAuth({ children }) {
  const { user, loading } = useAuth();
  if (loading) return null;
  if (!user) return <Navigate to="/login" replace />;
  return children;
}

export default function App() {
  return (
    <div className="app-shell">
      <Navbar />
      <main className="main">
        <Routes>
          <Route path="/" element={<Markets />} />
          <Route path="/markets/:id" element={<MarketDetail />} />
          <Route path="/recommendations" element={<Recommendations />} />
          <Route path="/login" element={<Login />} />
          <Route path="/register" element={<Register />} />
          <Route
            path="/portfolio"
            element={
              <RequireAuth>
                <Portfolio />
              </RequireAuth>
            }
          />
        </Routes>
      </main>
    </div>
  );
}
