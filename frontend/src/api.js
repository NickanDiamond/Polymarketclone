const TOKEN_KEY = "edge_token";

// In local dev, Vite's proxy (see vite.config.js) forwards relative "/api"
// calls to the backend, so BASE stays empty. In production there's no dev
// server to proxy for you — set VITE_API_URL (on Vercel: Project Settings
// -> Environment Variables) to your deployed backend's URL, e.g.
// https://edge-backend.up.railway.app
const BASE = import.meta.env.VITE_API_URL ? `${import.meta.env.VITE_API_URL}/api` : "/api";

export function getToken() {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token) {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

async function request(path, { method = "GET", body, auth = true } = {}) {
  const headers = { "Content-Type": "application/json" };
  if (auth) {
    const token = getToken();
    if (token) headers["Authorization"] = `Bearer ${token}`;
  }

  const res = await fetch(`${BASE}${path}`, {
    method,
    headers,
    body: body ? JSON.stringify(body) : undefined,
  });

  if (!res.ok) {
    let detail = res.statusText;
    try {
      const data = await res.json();
      detail = data.detail || JSON.stringify(data);
    } catch {
      // ignore, keep statusText
    }
    throw new Error(detail);
  }

  if (res.status === 204) return null;
  return res.json();
}

export const api = {
  register: (payload) => request("/auth/register", { method: "POST", body: payload, auth: false }),
  login: (payload) => request("/auth/login", { method: "POST", body: payload, auth: false }),
  me: () => request("/auth/me"),

  markets: (params = {}) => {
    const qs = new URLSearchParams(params).toString();
    return request(`/markets${qs ? `?${qs}` : ""}`, { auth: false });
  },
  market: (id) => request(`/markets/${id}`, { auth: false }),
  createMarket: (payload) => request("/markets", { method: "POST", body: payload }),
  resolveMarket: (id, outcome) =>
    request(`/markets/${id}/resolve`, { method: "POST", body: { outcome } }),

  placeBet: (payload) => request("/bets", { method: "POST", body: payload }),
  myBets: () => request("/bets/me"),

  recommendations: (limit = 10) => request(`/recommendations?limit=${limit}`, { auth: false }),
};
