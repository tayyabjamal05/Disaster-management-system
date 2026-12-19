/**
 * DISASTER AI - Theme Controller
 * Handles Light/Dark mode toggling and persistence
 */

window.ThemeManager = {
  STORAGE_KEY: "disaster_ai_theme",

  init() {
    const savedTheme = localStorage.getItem(this.STORAGE_KEY) || "light";
    this.setTheme(savedTheme);

    const toggleBtn = document.getElementById("themeToggleBtn");
    if (toggleBtn) {
      toggleBtn.addEventListener("click", () => this.toggleTheme());
    }
  },

  setTheme(theme) {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem(this.STORAGE_KEY, theme);

    const icon = document.getElementById("themeIcon");
    if (icon) {
      icon.setAttribute("data-lucide", theme === "dark" ? "sun" : "moon");
      if (window.lucide) window.lucide.createIcons();
    }

    // Refresh charts on theme switch
    if (window.ChartHelpers) {
      window.ChartHelpers.onThemeChange();
    }
  },

  toggleTheme() {
    const current = document.documentElement.getAttribute("data-theme") || "light";
    const next = current === "light" ? "dark" : "light";
    this.setTheme(next);
  },

  isDark() {
    return document.documentElement.getAttribute("data-theme") === "dark";
  }
};
