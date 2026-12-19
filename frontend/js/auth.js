/**
 * DISASTER AI - Client Authentication Controller
 * Verifies the server-side session, renders the signed-in user and handles logout.
 */

window.Auth = {
  user: null,

  /** Verify the session and hydrate the account chip. Redirects if signed out. */
  async init() {
    const data = await window.API.me();

    if (!data || !data.authenticated) {
      this.handleUnauthorized();
      return false;
    }

    this.user = data.user || {};
    this.renderUser();
    this.wireEvents();
    return true;
  },

  renderUser() {
    const name = this.user.full_name || this.user.email || "Operator";
    const initials = name
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((part) => part[0].toUpperCase())
      .join("") || "DA";

    const nameEl = document.getElementById("userName");
    const emailEl = document.getElementById("userEmail");
    const avatarEl = document.getElementById("userAvatar");

    if (nameEl) nameEl.textContent = name;
    if (emailEl) emailEl.textContent = this.user.email || "";
    if (avatarEl) avatarEl.textContent = initials;

    // Admin-only navigation: reveal the login-history link for admins and keep
    // non-admins off that view entirely.
    const adminNav = document.getElementById("navLoginHistory");
    if (adminNav) adminNav.classList.toggle("hidden", !this.user.is_admin);

    if (!this.user.is_admin && window.location.hash.replace("#", "").trim() === "login-history") {
      window.location.hash = "dashboard";
    }
  },

  wireEvents() {
    const menu = document.getElementById("userMenu");
    const trigger = document.getElementById("userMenuBtn");
    const logoutBtn = document.getElementById("logoutBtn");

    if (trigger && menu) {
      trigger.addEventListener("click", (e) => {
        e.stopPropagation();
        menu.classList.toggle("open");
      });
      document.addEventListener("click", () => menu.classList.remove("open"));
    }

    if (logoutBtn) {
      logoutBtn.addEventListener("click", () => this.logout());
    }
  },

  async logout() {
    try {
      await window.API.logout();
    } catch (err) {
      console.warn("Logout request failed:", err);
    }
    this.handleUnauthorized();
  },

  /** Redirect to the login page (used for expired/invalid sessions). */
  handleUnauthorized() {
    if (window.location.pathname.replace(/\/+$/, "") === "/login") return;
    window.location.replace("/login");
  }
};
