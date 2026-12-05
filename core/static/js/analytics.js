// Analytics dashboard: draws each panel's chart from the server's JSON, runs the Chart/Table
// toggles, and reloads the page when a filter changes.
//
// The tables are rendered by the server and show first. Once a chart is drawn, the panel
// switches to it (or to the view picked last time) and its Chart/Table toggle appears.
(function () {
  // Single blue series on the dark Business theme (same palette as the prototype).
  const C = { s1: "#338ced", s1hover: "#519ced", grid: "#303030", axis: "#474747", ink: "#efefef", ink2: "#9c9c9c" };

  const int = (n) => Math.round(n).toLocaleString("en-US");
  const usd = (n) => n.toLocaleString("en-US", { style: "currency", currency: "USD" });
  const shortUsd = (n) =>
    Math.abs(n) >= 1000 ? `${n < 0 ? "-" : ""}$${(Math.abs(n) / 1000).toFixed(Math.abs(n) >= 10000 ? 0 : 1)}k` : usd(Math.round(n)).replace(".00", "");

  function formats(spec) {
    if (spec.format === "usd") return { tick: shortUsd, exact: usd };
    const units = (v) => `${int(v)} ${spec.unit}`;
    return { tick: (v) => int(v), exact: units };
  }

  function tooltip(exact) {
    return {
      backgroundColor: "#0b0b0b", borderColor: "rgba(255,255,255,0.1)", borderWidth: 1,
      titleColor: C.ink2, bodyColor: C.ink, bodyFont: { weight: "bold" }, padding: 8,
      displayColors: false, callbacks: { label: (ctx) => exact(ctx.raw) },
    };
  }

  function draw(canvas, spec) {
    const f = formats(spec);
    const dataset = { data: spec.values, backgroundColor: C.s1, hoverBackgroundColor: C.s1hover, borderColor: C.s1 };
    if (spec.type === "line") {
      Object.assign(dataset, {
        borderWidth: 2, pointRadius: spec.values.length > 20 ? 0 : 3, pointHoverRadius: 5,
        pointHoverBorderColor: "#191919", pointHoverBorderWidth: 2, cubicInterpolationMode: "monotone",
      });
      return new Chart(canvas, {
        type: "line",
        data: { labels: spec.labels, datasets: [dataset] },
        options: {
          responsive: true, maintainAspectRatio: false,
          interaction: { mode: "index", intersect: false },
          plugins: { legend: { display: false }, tooltip: tooltip(f.exact) },
          scales: {
            x: { grid: { display: false }, border: { color: C.axis } },
            y: { beginAtZero: true, grid: { color: C.grid }, border: { display: false }, ticks: { callback: f.tick } },
          },
        },
      });
    }
    Object.assign(dataset, { borderRadius: 4, borderSkipped: "start", barPercentage: 0.75, categoryPercentage: 0.9, maxBarThickness: 18 });
    return new Chart(canvas, {
      type: "bar",
      data: { labels: spec.labels, datasets: [dataset] },
      options: {
        indexAxis: "y", responsive: true, maintainAspectRatio: false,
        interaction: { mode: "nearest", axis: "y", intersect: false },
        plugins: { legend: { display: false }, tooltip: tooltip(f.exact) },
        scales: {
          x: { grid: { color: C.grid }, border: { color: C.axis }, ticks: { callback: f.tick } },
          y: {
            grid: { display: false }, border: { color: C.axis },
            ticks: {
              color: C.ink,
              callback(value) {
                const label = this.getLabelForValue(value);
                return label.length > 28 ? label.slice(0, 27) + "…" : label;
              },
            },
          },
        },
      },
    });
  }

  function setView(panel, view) {
    panel.querySelector("[data-chart-wrap]").classList.toggle("hidden", view !== "chart");
    panel.querySelector("[data-table]").classList.toggle("hidden", view !== "table");
    panel.querySelectorAll("[data-view]").forEach((btn) => {
      const on = btn.dataset.view === view;
      btn.classList.toggle("btn-active", on);
      btn.setAttribute("aria-pressed", on);
    });
  }

  function setUpPanels() {
    const data = document.getElementById("analytics-charts");
    if (!data || typeof Chart === "undefined") return; // tables stay as they are
    Chart.defaults.color = C.ink2;
    Chart.defaults.borderColor = C.grid;
    const charts = JSON.parse(data.textContent);

    document.querySelectorAll("[data-panel]").forEach((panel) => {
      const spec = charts[panel.dataset.panel];
      if (!spec) return; // the reorder panel is a table only
      const key = `analytics-view-${panel.dataset.panel}`;
      const view = localStorage.getItem(key) === "table" ? "table" : "chart";
      setView(panel, "chart"); // the canvas must be visible to size itself
      draw(panel.querySelector("canvas"), spec);
      setView(panel, view);
      panel.querySelector("[data-toggle]").classList.remove("hidden");
      panel.querySelectorAll("[data-view]").forEach((btn) =>
        btn.addEventListener("click", () => {
          setView(panel, btn.dataset.view);
          localStorage.setItem(key, btn.dataset.view);
        }),
      );
    });
  }

  function setUpFilters() {
    const form = document.querySelector("form[data-analytics-filters]");
    if (!form) return;
    form.addEventListener("change", () => form.requestSubmit());
    // Back/Forward from the browser's page cache keeps what was last picked; the page's
    // URL (and so its rendered defaults) is the truth.
    window.addEventListener("pageshow", (event) => {
      if (event.persisted) form.reset();
    });
  }

  setUpFilters();
  setUpPanels();
})();
