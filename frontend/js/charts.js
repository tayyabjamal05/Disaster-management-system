/**
 * DISASTER AI - Chart Helpers
 * Standardized styles, palettes, and helper functions for Chart.js
 */

window.ChartHelpers = {
  instances: {},

  getThemeColors() {
    const isDark = window.ThemeManager ? window.ThemeManager.isDark() : false;
    return {
      textColor: isDark ? "#cbd5e1" : "#475569",
      gridColor: isDark ? "rgba(255, 255, 255, 0.07)" : "rgba(0, 0, 0, 0.06)",
      borderColor: isDark ? "#1f2937" : "#e2e8f0",
      tooltipBg: isDark ? "#1f2937" : "#0f172a",
      tooltipText: "#ffffff"
    };
  },

  destroy(id) {
    if (this.instances[id]) {
      this.instances[id].destroy();
      delete this.instances[id];
    }
  },

  createBarChart(canvasId, labels, datasets, options = {}) {
    this.destroy(canvasId);
    const canvas = document.getElementById(canvasId);
    if (!canvas) return null;

    const tc = this.getThemeColors();
    const ctx = canvas.getContext("2d");

    const defaultOptions = {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          display: datasets.length > 1,
          labels: { color: tc.textColor, font: { family: "'Plus Jakarta Sans', sans-serif", size: 12 } }
        },
        tooltip: {
          backgroundColor: tc.tooltipBg,
          titleColor: tc.tooltipText,
          bodyColor: tc.tooltipText,
          padding: 10,
          cornerRadius: 8
        }
      },
      scales: {
        x: {
          grid: { display: false },
          ticks: { color: tc.textColor, font: { family: "'Plus Jakarta Sans', sans-serif" } }
        },
        y: {
          grid: { color: tc.gridColor },
          ticks: { color: tc.textColor, font: { family: "'Plus Jakarta Sans', sans-serif" } },
          beginAtZero: true
        }
      }
    };

    const mergedOptions = { ...defaultOptions, ...options };
    const chart = new Chart(ctx, {
      type: "bar",
      data: { labels, datasets },
      options: mergedOptions
    });

    this.instances[canvasId] = chart;
    return chart;
  },

  createDoughnutChart(canvasId, labels, data, colors) {
    this.destroy(canvasId);
    const canvas = document.getElementById(canvasId);
    if (!canvas) return null;

    const tc = this.getThemeColors();
    const ctx = canvas.getContext("2d");

    const chart = new Chart(ctx, {
      type: "doughnut",
      data: {
        labels,
        datasets: [{
          data,
          backgroundColor: colors,
          borderWidth: 2,
          borderColor: tc.borderColor
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: "68%",
        plugins: {
          legend: {
            position: "bottom",
            labels: { color: tc.textColor, font: { family: "'Plus Jakarta Sans', sans-serif", size: 12 }, padding: 16 }
          },
          tooltip: {
            backgroundColor: tc.tooltipBg,
            titleColor: tc.tooltipText,
            bodyColor: tc.tooltipText,
            padding: 10,
            cornerRadius: 8
          }
        }
      }
    });

    this.instances[canvasId] = chart;
    return chart;
  },

  createRadarChart(canvasId, labels, datasets) {
    this.destroy(canvasId);
    const canvas = document.getElementById(canvasId);
    if (!canvas) return null;

    const tc = this.getThemeColors();
    const ctx = canvas.getContext("2d");

    const chart = new Chart(ctx, {
      type: "radar",
      data: { labels, datasets },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: {
            position: "bottom",
            labels: { color: tc.textColor, font: { family: "'Plus Jakarta Sans', sans-serif", size: 11 } }
          }
        },
        scales: {
          r: {
            angleLines: { color: tc.gridColor },
            grid: { color: tc.gridColor },
            pointLabels: { color: tc.textColor, font: { size: 10.5 } },
            ticks: { display: false }
          }
        }
      }
    });

    this.instances[canvasId] = chart;
    return chart;
  },

  onThemeChange() {
    // Redraw charts with new colors
    if (window.Dashboard && typeof window.Dashboard.renderCharts === "function") {
      window.Dashboard.renderCharts();
    }
  }
};
