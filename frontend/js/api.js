/**
 * DISASTER AI - API Client
 * Wraps all REST communication with Flask backend.
 *
 * All application endpoints require an authenticated session. Requests are sent
 * same-origin with credentials so the server-side session cookie is included.
 */

function getApiBase() {
  // If served directly from Flask on port 5000
  if (window.location.protocol.startsWith("http") && window.location.port === "5000") {
    return window.location.origin;
  }
  // If opened via VS Code Live Server (port 5500, etc.), file://, or another dev server
  return "http://127.0.0.1:5000";
}

const API_BASE = getApiBase();
window.API_BASE = API_BASE;

function isOnLoginPage() {
  return window.location.pathname.replace(/\/+$/, "") === "/login";
}

/**
 * Core fetch wrapper: always sends the session cookie and, on an expired/invalid
 * session (401), hands control to the auth layer which redirects to the login page.
 */
async function request(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    credentials: "include",
    ...options
  });

  if (res.status === 401 && !isOnLoginPage() && window.Auth && typeof window.Auth.handleUnauthorized === "function") {
    window.Auth.handleUnauthorized();
  }
  return res;
}

/**
 * JSON request helper. Always sends the session cookie and throws an Error
 * carrying the server-provided message (plus status / code / details) when the
 * request is rejected - used by the authentication and CRUD endpoints.
 */
async function jsonRequest(path, options = {}) {
  let res;
  try {
    res = await request(path, options);
  } catch (networkErr) {
    throw new Error(`Cannot connect to the server at ${API_BASE}. Please ensure 'python server.py' is running.`);
  }

  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const err = new Error(data.error || `Request failed with status ${res.status}`);
    err.status = res.status;
    err.code = data.code;
    err.details = data.details;
    throw err;
  }
  return data;
}

/**
 * POST helper for the authentication endpoints. Throws an Error (with the
 * server-provided message) when the request is rejected.
 */
async function authRequest(path, body) {
  return jsonRequest(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body || {})
  });
}

/** Build a "Content-Type: application/json" request body for write calls. */
function jsonBody(method, payload) {
  return {
    method,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload || {})
  };
}

window.API = {
  // ---------------------------------------------------------------
  // Authentication
  // ---------------------------------------------------------------
  async signup(fullName, email, password) {
    return authRequest("/api/auth/signup", { full_name: fullName, email, password });
  },

  async login(email, password) {
    return authRequest("/api/auth/login", { email, password });
  },

  async logout() {
    return authRequest("/api/auth/logout", {});
  },

  async me() {
    try {
      const res = await request("/api/auth/me");
      if (!res.ok) return null;
      return await res.json();
    } catch (err) {
      console.warn("Session check failed:", err);
      return null;
    }
  },

  /** Fetch recent login attempts from the login_logs table (admin only). */
  async getLoginHistory(params = {}) {
    const query = new URLSearchParams();
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== "") {
        query.append(key, value);
      }
    });
    const qs = query.toString();
    return jsonRequest(`/api/auth/login-history${qs ? `?${qs}` : ""}`);
  },

  // ---------------------------------------------------------------
  // Application data (session protected)
  // ---------------------------------------------------------------
  async getHealth() {
    try {
      const res = await request("/api/health");
      if (!res.ok) throw new Error(`Health status: ${res.status}`);
      return await res.json();
    } catch (err) {
      console.warn("API health check failed:", err);
      return null;
    }
  },

  async getDashboard() {
    try {
      const res = await request("/api/dashboard");
      if (!res.ok) throw new Error(`Dashboard status: ${res.status}`);
      return await res.json();
    } catch (err) {
      console.error("Failed to load dashboard data:", err);
      return null;
    }
  },

  async getModels() {
    try {
      const res = await request("/api/models");
      if (!res.ok) throw new Error(`Models status: ${res.status}`);
      return await res.json();
    } catch (err) {
      console.error("Failed to load models metadata:", err);
      return null;
    }
  },

  async getResults() {
    try {
      const res = await request("/api/results");
      if (!res.ok) throw new Error(`Results status: ${res.status}`);
      return await res.json();
    } catch (err) {
      console.error("Failed to load results:", err);
      return null;
    }
  },

  async getDatasets() {
    try {
      const res = await request("/api/datasets");
      if (!res.ok) throw new Error(`Datasets status: ${res.status}`);
      return await res.json();
    } catch (err) {
      console.error("Failed to load datasets:", err);
      return null;
    }
  },

  async getDatasetPreview(name) {
    try {
      const res = await request(`/api/datasets/preview?name=${encodeURIComponent(name)}`);
      if (!res.ok) throw new Error(`Preview status: ${res.status}`);
      return await res.json();
    } catch (err) {
      console.error("Failed to preview dataset:", err);
      return null;
    }
  },

  async predict(disaster, payload) {
    let res;
    try {
      res = await request(`/api/predict/${disaster}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
    } catch (networkErr) {
      throw new Error(`Cannot connect to ML Backend at ${API_BASE}. Please ensure 'python server.py' is running in your terminal.`);
    }

    if (!res.ok) {
      const errData = await res.json().catch(() => ({}));
      if (res.status === 401) {
        throw new Error("Your session has expired. Please sign in again.");
      }
      if (res.status === 405) {
        throw new Error(`Prediction endpoint returned 405. Please make sure requests are reaching the Python Flask server at ${API_BASE} and that 'python server.py' is running.`);
      }
      throw new Error(errData.details || errData.error || `Prediction failed with status ${res.status}`);
    }
    return await res.json();
  },

  async getFeatureImportance(disaster) {
    try {
      const res = await request(`/api/feature-importance/${disaster}`);
      if (!res.ok) throw new Error(`Feature importance status: ${res.status}`);
      return await res.json();
    } catch (err) {
      console.error("Failed to load feature importance:", err);
      return null;
    }
  },

  // ---------------------------------------------------------------
  // Disaster Records (authenticated CRUD)
  // ---------------------------------------------------------------
  async listDisasters(params = {}) {
    const query = new URLSearchParams();
    Object.entries(params).forEach(([key, value]) => {
      if (value !== undefined && value !== null && value !== "") {
        query.append(key, value);
      }
    });
    const qs = query.toString();
    return jsonRequest(`/api/disasters${qs ? `?${qs}` : ""}`);
  },

  async getDisaster(id) {
    return jsonRequest(`/api/disasters/${id}`);
  },

  async createDisaster(payload) {
    return jsonRequest("/api/disasters", jsonBody("POST", payload));
  },

  async updateDisaster(id, payload) {
    return jsonRequest(`/api/disasters/${id}`, jsonBody("PUT", payload));
  },

  async patchDisaster(id, payload) {
    return jsonRequest(`/api/disasters/${id}`, jsonBody("PATCH", payload));
  },

  async deleteDisaster(id) {
    return jsonRequest(`/api/disasters/${id}`, { method: "DELETE" });
  }
};
