/* Control room dashboard: polls /admin/api/dashboard and redraws.
   Polling every few seconds keeps the screen close to real time without
   needing WebSockets or extra AWS services. */
(function () {
  "use strict";
  var esc = DisasterMaps.escapeHtml;
  var ago = DisasterMaps.timeAgo;
  var SEV = DisasterMaps.SEVERITY;

  var INK_2 = "#4A5563";
  var GRID = "#E3E8EE";
  var FIELD = "#1D4E89";

  Chart.defaults.font.family = "'Public Sans', system-ui, sans-serif";
  Chart.defaults.font.size = 12;
  Chart.defaults.color = INK_2;
  Chart.defaults.plugins.legend.display = false;
  Chart.defaults.animation = { duration: 300 };

  var map, incidentLayer, firstFit = true, charts = {};

  function axis(extra) {
    return Object.assign({
      grid: { color: GRID, drawTicks: false }, border: { display: false },
      ticks: { padding: 6, precision: 0 },
    }, extra || {});
  }

  function makeCharts() {
    charts.timeline = new Chart(document.getElementById("chartTimeline"), {
      type: "line",
      data: { labels: [], datasets: [{ label: "Reports", data: [], borderColor: FIELD, borderWidth: 2,
        pointRadius: 0, pointHoverRadius: 5, pointBackgroundColor: FIELD, cubicInterpolationMode: "monotone", fill: false }] },
      options: {
        maintainAspectRatio: false,
        interaction: { mode: "index", intersect: false },
        scales: { x: axis({ grid: { display: false }, ticks: { maxTicksLimit: 8, autoSkip: true } }),
                  y: axis({ beginAtZero: true, suggestedMax: 4 }) },
        plugins: { tooltip: { callbacks: { label: function (c) {
          return c.parsed.y + (c.parsed.y === 1 ? " report" : " reports"); } } } },
      },
    });
    charts.type = new Chart(document.getElementById("chartType"), {
      type: "bar",
      data: { labels: [], datasets: [{ label: "Open incidents", data: [], backgroundColor: FIELD,
        borderRadius: 4, borderSkipped: "start", maxBarThickness: 22 }] },
      options: { indexAxis: "y", maintainAspectRatio: false,
        scales: { x: axis({ beginAtZero: true }), y: axis({ grid: { display: false } }) } },
    });
    charts.severity = new Chart(document.getElementById("chartSeverity"), {
      type: "bar",
      data: { labels: [], datasets: [{ label: "Open incidents", data: [], backgroundColor: [],
        borderRadius: 4, borderSkipped: "start", maxBarThickness: 44 }] },
      options: { maintainAspectRatio: false,
        scales: { x: axis({ grid: { display: false } }), y: axis({ beginAtZero: true }) } },
    });
  }

  function hourLabel(iso) {
    var d = new Date(iso);
    return d.toLocaleTimeString([], { hour: "numeric" });
  }

  function setText(id, value) { document.getElementById(id).textContent = value; }

  function render(d) {
    var k = d.kpis;
    setText("kOpen", k.open_incidents);
    setText("kNew", k.new_unreviewed);
    setText("kCritical", k.critical_open);
    setText("kHelp", k.pending_help);
    setText("kOcc", k.occupancy_pct + "%");
    setText("kBeds", k.free_beds);
    setText("kVol", k.available_volunteers);
    setText("kDeployed", k.deployed_volunteers);
    setText("kLow", k.low_stock);
    document.querySelector(".kpi-alert").classList.toggle("is-hot", k.critical_open > 0);

    // Map
    if (incidentLayer) map.removeLayer(incidentLayer);
    incidentLayer = DisasterMaps.incidentLayer(d.incidents, true).addTo(map);
    if (firstFit) { DisasterMaps.fit(map, [incidentLayer], 12); firstFit = false; }

    // Priority queue
    var q = document.getElementById("queue");
    q.innerHTML = d.queue.length ? d.queue.map(function (i) {
      return '<li><a href="' + esc(i.url) + '">' +
        '<span class="score">' + i.score + "</span>" +
        '<span class="q-body"><strong>' + esc(i.type) + "</strong> " +
        '<span class="sev-badge sev-' + i.severity.toLowerCase() + '">' + esc(i.severity) + "</span><br>" +
        '<span class="meta">' + esc(i.place || "Pin only") + " · " + ago(i.when) + " · " + esc(i.status) + "</span></span></a></li>";
    }).join("") : '<li class="empty">No open incidents.</li>';

    // Charts
    charts.timeline.data.labels = d.timeline.map(function (t) { return hourLabel(t.hour); });
    charts.timeline.data.datasets[0].data = d.timeline.map(function (t) { return t.count; });
    charts.timeline.update();
    charts.type.data.labels = d.by_type.map(function (t) { return t.label; });
    charts.type.data.datasets[0].data = d.by_type.map(function (t) { return t.count; });
    charts.type.update();
    charts.severity.data.labels = d.by_severity.map(function (s) { return s.label; });
    charts.severity.data.datasets[0].data = d.by_severity.map(function (s) { return s.count; });
    charts.severity.data.datasets[0].backgroundColor = d.by_severity.map(function (s) { return SEV[s.label].color; });
    charts.severity.update();

    // Lists
    document.getElementById("helpList").innerHTML = d.help.length ? d.help.map(function (h) {
      return '<li><span class="sev-badge sev-' + h.urgency.toLowerCase() + '">' + esc(h.urgency) + "</span>" +
        "<span><strong>" + esc(h.need) + "</strong> for " + h.people + " · " + esc(h.place || "pin only") +
        '<br><span class="meta">' + ago(h.when) + "</span></span></li>";
    }).join("") : '<li class="empty">Nobody is waiting. Good.</li>';

    document.getElementById("stockList").innerHTML = d.low_stock.length ? d.low_stock.map(function (r) {
      return '<li><span class="low-tag"><i class="bi bi-exclamation-triangle-fill"></i></span>' +
        "<span><strong>" + esc(r.name) + "</strong>: " + r.quantity + " " + esc(r.unit) +
        ' left<br><span class="meta">Minimum ' + r.min + (r.location ? " · " + esc(r.location) : "") + "</span></span></li>";
    }).join("") : '<li class="empty">All supplies are above their minimum.</li>';

    setText("lastUpdated", "Live · updated " + new Date().toLocaleTimeString() + " · " + d.server);
  }

  function start(url, seconds) {
    map = DisasterMaps.baseMap("dashMap");
    makeCharts();
    function load() {
      fetch(url, { headers: { Accept: "application/json" }, credentials: "same-origin" })
        .then(function (r) {
          if (r.redirected || r.status === 401 || r.status === 403) { location.reload(); throw new Error("auth"); }
          return r.json();
        })
        .then(render)
        .catch(function (e) {
          if (e.message !== "auth") setText("lastUpdated", "Connection lost, retrying…");
        });
    }
    load();
    setInterval(function () { if (!document.hidden) load(); }, Math.max(5, seconds) * 1000);
  }

  window.Dashboard = { start: start };
})();
