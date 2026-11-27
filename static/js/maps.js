/* Shared helpers: Leaflet maps, location picker and form checks.
   Maps use OpenStreetMap tiles (free, no API key). */
(function () {
  "use strict";

  // Default view: Patiala, Punjab. Change to your own city if you like.
  var DEFAULT_CENTER = [30.34, 76.39];
  var DEFAULT_ZOOM = 11;

  var SEVERITY = {
    Critical: { color: "#B42318", radius: 11 },
    High: { color: "#C4500F", radius: 9 },
    Medium: { color: "#A16207", radius: 8 },
    Low: { color: "#2F6F4E", radius: 7 },
  };

  function escapeHtml(value) {
    return String(value == null ? "" : value).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function timeAgo(iso) {
    if (!iso) return "";
    var secs = (Date.now() - new Date(iso).getTime()) / 1000;
    if (secs < 60) return "just now";
    if (secs < 3600) return Math.floor(secs / 60) + " min ago";
    if (secs < 86400) return Math.floor(secs / 3600) + " h ago";
    return Math.floor(secs / 86400) + " d ago";
  }

  function baseMap(id, zoom) {
    var map = L.map(id, { scrollWheelZoom: false }).setView(DEFAULT_CENTER, zoom || DEFAULT_ZOOM);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(map);
    map.on("click focus", function () { map.scrollWheelZoom.enable(); });
    return map;
  }

  var shelterIcon = L.divIcon({
    className: "shelter-pin",
    html: '<i class="bi bi-house-fill" aria-hidden="true"></i>',
    iconSize: [24, 24], iconAnchor: [12, 12],
  });

  function incidentLayer(incidents, linkUrls) {
    var layer = L.featureGroup();
    incidents.forEach(function (i) {
      var s = SEVERITY[i.severity] || SEVERITY.Low;
      var marker = L.circleMarker([i.lat, i.lng], {
        radius: s.radius, color: "#ffffff", weight: 2, fillColor: s.color, fillOpacity: 0.9,
      });
      var html = "<strong>" + escapeHtml(i.type) + "</strong> · " + escapeHtml(i.severity) +
        (i.place ? "<br>" + escapeHtml(i.place) : "") +
        (i.when ? "<br><small>" + timeAgo(i.when) + "</small>" : "") +
        (linkUrls && i.url ? '<br><a href="' + escapeHtml(i.url) + '">Open incident #' + i.id + "</a>" : "");
      marker.bindPopup(html);
      layer.addLayer(marker);
    });
    return layer;
  }

  function shelterLayer(shelters) {
    var layer = L.featureGroup();
    shelters.forEach(function (s) {
      L.marker([s.lat, s.lng], { icon: shelterIcon, title: s.name })
        .bindPopup("<strong>" + escapeHtml(s.name) + "</strong><br>" + escapeHtml(s.status) +
          " · " + s.free + " places free")
        .addTo(layer);
    });
    return layer;
  }

  function fit(map, layers, zoom) {
    var bounds = null;
    layers.forEach(function (l) {
      if (l.getLayers().length) {
        bounds = bounds ? bounds.extend(l.getBounds()) : l.getBounds();
      }
    });
    if (bounds && bounds.isValid()) {
      map.fitBounds(bounds.pad(0.15), { maxZoom: zoom || 13 });
    }
  }

  /* Read-only map of incidents + shelters */
  function overview(id, incidents, shelters, zoom) {
    var map = baseMap(id, zoom);
    var a = incidentLayer(incidents || [], false).addTo(map);
    var b = shelterLayer(shelters || []).addTo(map);
    fit(map, [a, b], zoom);
    return map;
  }

  /* Click-to-pick location, plus optional "Use my location" button */
  function picker(mapId, latId, lngId, buttonId, statusId, errorId) {
    var latInput = document.getElementById(latId);
    var lngInput = document.getElementById(lngId);
    var status = statusId ? document.getElementById(statusId) : null;
    var map = baseMap(mapId);
    var marker = null;

    function place(lat, lng, zoomIn) {
      lat = Number(lat); lng = Number(lng);
      latInput.value = lat.toFixed(6);
      lngInput.value = lng.toFixed(6);
      if (marker) { marker.setLatLng([lat, lng]); }
      else {
        marker = L.marker([lat, lng], { draggable: true }).addTo(map);
        marker.on("dragend", function (e) {
          var p = e.target.getLatLng(); place(p.lat, p.lng, false);
        });
      }
      if (zoomIn) map.setView([lat, lng], 15);
      if (status) status.textContent = "Pin placed at " + lat.toFixed(5) + ", " + lng.toFixed(5) + ". Drag it to adjust.";
    }

    if (latInput.value && lngInput.value) place(latInput.value, lngInput.value, true);
    map.on("click", function (e) { place(e.latlng.lat, e.latlng.lng, false); });

    var button = buttonId ? document.getElementById(buttonId) : null;
    var errorBox = errorId ? document.getElementById(errorId) : null;
    if (button) {
      button.addEventListener("click", function () {
        function fail(msg) {
          if (errorBox) { errorBox.textContent = msg; errorBox.classList.remove("d-none"); }
        }
        if (!window.isSecureContext) {
          return fail("Your browser only shares location on secure (https) sites. Tap the map to drop a pin instead.");
        }
        if (!navigator.geolocation) return fail("This browser can't share location. Tap the map instead.");
        button.disabled = true;
        button.textContent = "Finding you…";
        navigator.geolocation.getCurrentPosition(function (pos) {
          place(pos.coords.latitude, pos.coords.longitude, true);
          button.disabled = false;
          button.innerHTML = '<i class="bi bi-crosshair me-1"></i>Use my location';
          if (errorBox) errorBox.classList.add("d-none");
        }, function () {
          button.disabled = false;
          button.innerHTML = '<i class="bi bi-crosshair me-1"></i>Use my location';
          fail("Location access was blocked. Tap the map to drop a pin instead.");
        }, { enableHighAccuracy: true, timeout: 10000 });
      });
    }
    return map;
  }

  /* Bootstrap-style validation + "location required" check + no double submit */
  function guardForm(formId, buttonId, busyText, opts) {
    var form = document.getElementById(formId);
    var button = document.getElementById(buttonId);
    opts = opts || {};
    form.addEventListener("submit", function (e) {
      var lat = form.querySelector('[name="latitude"]');
      var pinMissing = lat && !lat.value;
      if (pinMissing && opts.optionalPin) {
        var alt = form.querySelector('[name="' + opts.optionalPin + '"]');
        pinMissing = !(alt && alt.value.trim());
      }
      var status = form.querySelector("#pinStatus");
      if (status) status.classList.toggle("text-danger", !!pinMissing);
      if (pinMissing && status) {
        status.textContent = opts.optionalPin
          ? "Drop a pin on the map or type an address."
          : "Drop a pin on the map so responders can find the place.";
      }
      if (!form.checkValidity() || pinMissing) {
        e.preventDefault();
        form.classList.add("was-validated");
        var firstBad = form.querySelector(":invalid") || status;
        if (firstBad && firstBad.scrollIntoView) firstBad.scrollIntoView({ behavior: "smooth", block: "center" });
        return;
      }
      button.disabled = true;
      button.textContent = busyText;
    });
  }

  function photoPreview(inputId, imgId, maxMb) {
    var input = document.getElementById(inputId);
    var img = document.getElementById(imgId);
    input.addEventListener("change", function () {
      var file = input.files && input.files[0];
      input.setCustomValidity("");
      if (!file) { img.classList.add("d-none"); return; }
      if (file.size > maxMb * 1024 * 1024) {
        input.setCustomValidity("Choose a photo under " + maxMb + " MB.");
        input.reportValidity();
        img.classList.add("d-none");
        return;
      }
      img.src = URL.createObjectURL(file);
      img.classList.remove("d-none");
    });
  }

  window.DisasterMaps = {
    overview: overview, picker: picker, guardForm: guardForm, photoPreview: photoPreview,
    baseMap: baseMap, incidentLayer: incidentLayer, fit: fit,
    escapeHtml: escapeHtml, timeAgo: timeAgo, SEVERITY: SEVERITY,
  };
})();
