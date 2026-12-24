const API_BASE = process.env.NEXT_PUBLIC_API_URL || "/backend";

async function request(path, options = {}) {
  let res;
  try {
    res = await fetch(`${API_BASE}${path}`, {
      credentials: "include",
      headers: {
        "Content-Type": "application/json",
        ...(options.headers || {}),
      },
      ...options,
    });
  } catch (err) {
    throw new Error(
      `Backend unreachable (${err.message}). Ensure FastAPI is running on port 8000.`
    );
  }

  const rawText = await res.text();
  let data = {};
  try {
    data = rawText ? JSON.parse(rawText) : {};
  } catch {
    data = {};
  }

  if (!res.ok) {
    if (res.status >= 500 && !data.detail) {
      throw new Error(
        "FastAPI backend is not reachable on port 8000. Start it in Terminal 1 with: uvicorn app.main:app --reload"
      );
    }
    const err = new Error(data.detail || `Request failed (${res.status})`);
    err.status = res.status;
    throw err;
  }
  return data;
}

export const api = {
  baseUrl: API_BASE,
  getHealth: () => request("/health?check_db=true"),
  getLlmStatus: () => request("/llm/status"),

  // Auth
  register: (payload) =>
    request("/api/auth/register", { method: "POST", body: JSON.stringify(payload) }),
  login: (payload) =>
    request("/api/auth/login", { method: "POST", body: JSON.stringify(payload) }),
  logout: () => request("/api/auth/logout", { method: "POST" }),
  me: () => request("/api/auth/me"),
  demoAccounts: () => request("/api/auth/demo-accounts"),

  // Candidate & Public
  listPublicJobs: () => request("/api/jobs"),
  listMyApplications: () => request("/api/my-applications"),
  applyCandidate: (reqId, payload) =>
    request(`/api/requisitions/${reqId}/apply`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  submitOfferResponse: (reqId, payload) =>
    request(`/api/workflows/${reqId}/offer-response`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  // Manager & HR Admin
  listRequisitions: () => request("/api/requisitions"),
  getWorkflow: (reqId) => request(`/api/workflows/${reqId}`),
  startWorkflow: (payload) =>
    request("/api/workflows/start", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  submitJdApproval: (reqId, payload) =>
    request(`/api/workflows/${reqId}/jd-approval`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  submitInterviewDecision: (reqId, payload) =>
    request(`/api/workflows/${reqId}/interview-decision`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  // HR Admin Only
  fastForwardTimer: (reqId) =>
    request(`/api/workflows/${reqId}/timer/fast-forward`, {
      method: "POST",
    }),
  submitRenegotiationApproval: (reqId, payload) =>
    request(`/api/workflows/${reqId}/renegotiate-approval`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  seedKnowledge: () => request("/api/knowledge/seed", { method: "POST" }),
  searchKnowledge: (query) =>
    request(`/api/knowledge/search?q=${encodeURIComponent(query)}`),
};
