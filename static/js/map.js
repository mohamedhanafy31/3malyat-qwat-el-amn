/* خريطة محافظة السويس الأوفلاين — MapLibre GL JS + شرائح Shortbread محلية */
(function () {
  "use strict";

  const SUEZ_BOUNDS = [
    [31.832933259, 28.946099521],
    [32.853332288, 30.271140259],
  ];
  const PAN_BOUNDS = [
    [31.55, 28.70],
    [33.15, 30.50],
  ];
  const SUEZ_CENTER = [32.343133, 29.608620];

  const PALETTES = {
    light: {
      bg: "#f2efe9",
      water: "#c5ddf0",
      waterLine: "#9ec3e0",
      park: "#dce8d5",
      landResidential: "#ebe7df",
      landIndustrial: "#e3e0dc",
      building: "#dcd6cb",
      buildingLine: "#c4bdb0",
      motorway: "#e59a4b",
      motorwayCasing: "#c27428",
      trunk: "#ebad63",
      primary: "#f3cb77",
      secondary: "#f8e4a8",
      street: "#ffffff",
      streetCasing: "#cfc9be",
      rail: "#8e97a4",
      boundary: "#7b8798",
      textPrimary: "#1b2430",
      textSecondary: "#3a4553",
      textWater: "#2b5c84",
      halo: "#ffffff",
    },
    dark: {
      bg: "#0b1422",
      water: "#0a2038",
      waterLine: "#163b61",
      park: "#11241c",
      landResidential: "#121d2e",
      landIndustrial: "#161f2d",
      building: "#1a283d",
      buildingLine: "#283b56",
      motorway: "#c77d34",
      motorwayCasing: "#7a4716",
      trunk: "#b57d3e",
      primary: "#9c8343",
      secondary: "#5b6a82",
      street: "#283952",
      streetCasing: "#162233",
      rail: "#566882",
      boundary: "#5d7394",
      textPrimary: "#e8edf5",
      textSecondary: "#b8c6da",
      textWater: "#7fb4e0",
      halo: "#0b1422",
    },
  };

  let map = null;
  let rtlPluginLoaded = false;
  let savedLocations = [];
  let placeIndex = [];
  let visibleResultLimit = 30;
  let locationsRevision = "";
  let savedMarkers = [];
  let selectedMarker = null;
  let editingId = null;
  let pendingPoint = null;
  let pickingPoint = false;
  let formDraft = null;

  const THEME_PAINT_SPEC = [
    ["background", "background-color", "bg"],
    ["land-residential", "fill-color", "landResidential"],
    ["land-industrial", "fill-color", "landIndustrial"],
    ["land-green", "fill-color", "park"],
    ["ocean", "fill-color", "water"],
    ["water-polygons", "fill-color", "water"],
    ["water-lines", "line-color", "waterLine"],
    ["buildings", "fill-color", "building"],
    ["buildings", "fill-outline-color", "buildingLine"],
    ["streets-casing", "line-color", "streetCasing"],
    ["streets-minor", "line-color", "street"],
    ["streets-secondary", "line-color", "secondary"],
    ["streets-primary", "line-color", "primary"],
    ["streets-trunk", "line-color", "trunk"],
    ["streets-motorway", "line-color", "motorway"],
    ["railways", "line-color", "rail"],
    ["boundaries-admin", "line-color", "boundary"],
    ["water-labels", "text-color", "textWater"],
    ["water-labels", "text-halo-color", "halo"],
    ["street-labels", "text-color", "textSecondary"],
    ["street-labels", "text-halo-color", "halo"],
    ["place-labels-minor", "text-color", "textSecondary"],
    ["place-labels-minor", "text-halo-color", "halo"],
    ["place-labels-major", "text-color", "textPrimary"],
    ["place-labels-major", "text-halo-color", "halo"],
    ["suez-outline", "line-color", "boundary"],
    ["place-clusters", "circle-color", "textWater"],
    ["place-clusters", "circle-stroke-color", "halo"],
    ["place-cluster-count", "text-color", "halo"],
    ["place-points", "circle-color", "textWater"],
    ["place-points", "circle-stroke-color", "halo"],
    ["place-labels", "text-color", "textPrimary"],
    ["place-labels", "text-halo-color", "halo"],
  ];

  function applyThemePaint(targetMap, theme) {
    if (!targetMap) return;
    const palette = PALETTES[theme] || PALETTES.light;
    if (!targetMap.isStyleLoaded()) {
      targetMap.once("style.load", function () {
        applyThemePaint(targetMap, currentTheme());
      });
      return;
    }
    for (let i = 0; i < THEME_PAINT_SPEC.length; i++) {
      const spec = THEME_PAINT_SPEC[i];
      if (targetMap.getLayer(spec[0])) {
        targetMap.setPaintProperty(spec[0], spec[1], palette[spec[2]]);
      }
    }
    targetMap.resize();
    targetMap.triggerRepaint();
  }

  function currentTheme() {
    return document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
  }

  function toAbsUrl(pathOrTemplate) {
    if (!pathOrTemplate) return "";
    if (/^https?:\/\//i.test(pathOrTemplate)) return pathOrTemplate;
    return window.location.origin + (pathOrTemplate.startsWith("/") ? "" : "/") + pathOrTemplate;
  }

  function buildStyle(theme, tilesUrl, glyphsUrl, boundaryUrl) {
    const p = PALETTES[theme] || PALETTES.light;
    const labelName = ["coalesce", ["get", "name"], ["get", "name_en"]];

    return {
      version: 8,
      name: "Suez Shortbread Offline",
      glyphs: toAbsUrl(glyphsUrl),
      sources: {
        shortbread: {
          type: "vector",
          tiles: [toAbsUrl(tilesUrl)],
          minzoom: 0,
          maxzoom: 14,
          bounds: [31.55, 28.70, 33.15, 30.50],
        },
        "suez-boundary": { type: "geojson", data: toAbsUrl(boundaryUrl) },
      },
      layers: [
        {
          id: "background",
          type: "background",
          paint: { "background-color": p.bg },
        },
        {
          id: "land-residential",
          type: "fill",
          source: "shortbread",
          "source-layer": "land",
          filter: ["in", ["get", "kind"], ["literal", ["residential", "commercial", "retail"]]],
          paint: { "fill-color": p.landResidential },
        },
        {
          id: "land-industrial",
          type: "fill",
          source: "shortbread",
          "source-layer": "land",
          filter: ["in", ["get", "kind"], ["literal", ["industrial", "quarry", "construction"]]],
          paint: { "fill-color": p.landIndustrial },
        },
        {
          id: "land-green",
          type: "fill",
          source: "shortbread",
          "source-layer": "land",
          filter: ["in", ["get", "kind"], ["literal", ["park", "forest", "grass", "farmland", "orchard", "cemetery"]]],
          paint: { "fill-color": p.park, "fill-opacity": 0.75 },
        },
        {
          id: "ocean",
          type: "fill",
          source: "shortbread",
          "source-layer": "ocean",
          paint: { "fill-color": p.water },
        },
        {
          id: "water-polygons",
          type: "fill",
          source: "shortbread",
          "source-layer": "water_polygons",
          paint: { "fill-color": p.water },
        },
        {
          id: "water-lines",
          type: "line",
          source: "shortbread",
          "source-layer": "water_lines",
          paint: {
            "line-color": p.waterLine,
            "line-width": ["interpolate", ["linear"], ["zoom"], 8, 1, 14, 3],
          },
        },
        {
          id: "buildings",
          type: "fill",
          source: "shortbread",
          "source-layer": "buildings",
          minzoom: 13,
          paint: {
            "fill-color": p.building,
            "fill-outline-color": p.buildingLine,
            "fill-opacity": 0.85,
          },
        },
        {
          id: "streets-casing",
          type: "line",
          source: "shortbread",
          "source-layer": "streets",
          filter: ["!=", ["get", "rail"], true],
          layout: { "line-cap": "round", "line-join": "round" },
          paint: {
            "line-color": p.streetCasing,
            "line-width": [
              "interpolate", ["linear"], ["zoom"],
              9, ["match", ["get", "kind"], ["motorway", "trunk"], 3.5, "primary", 2.8, 1.2],
              14, ["match", ["get", "kind"], "motorway", 10, ["trunk", "primary"], 8, "secondary", 6.5, 4.5],
            ],
          },
        },
        {
          id: "streets-minor",
          type: "line",
          source: "shortbread",
          "source-layer": "streets",
          filter: ["all", ["!=", ["get", "rail"], true], ["!", ["in", ["get", "kind"], ["literal", ["motorway", "trunk", "primary", "secondary"]]]]],
          layout: { "line-cap": "round", "line-join": "round" },
          paint: {
            "line-color": p.street,
            "line-width": ["interpolate", ["linear"], ["zoom"], 10, 0.8, 14, 3.2],
          },
        },
        {
          id: "streets-secondary",
          type: "line",
          source: "shortbread",
          "source-layer": "streets",
          filter: ["==", ["get", "kind"], "secondary"],
          layout: { "line-cap": "round", "line-join": "round" },
          paint: {
            "line-color": p.secondary,
            "line-width": ["interpolate", ["linear"], ["zoom"], 9, 1.4, 14, 5],
          },
        },
        {
          id: "streets-primary",
          type: "line",
          source: "shortbread",
          "source-layer": "streets",
          filter: ["==", ["get", "kind"], "primary"],
          layout: { "line-cap": "round", "line-join": "round" },
          paint: {
            "line-color": p.primary,
            "line-width": ["interpolate", ["linear"], ["zoom"], 8, 1.6, 14, 6.2],
          },
        },
        {
          id: "streets-trunk",
          type: "line",
          source: "shortbread",
          "source-layer": "streets",
          filter: ["==", ["get", "kind"], "trunk"],
          layout: { "line-cap": "round", "line-join": "round" },
          paint: {
            "line-color": p.trunk,
            "line-width": ["interpolate", ["linear"], ["zoom"], 7, 1.8, 14, 6.8],
          },
        },
        {
          id: "streets-motorway",
          type: "line",
          source: "shortbread",
          "source-layer": "streets",
          filter: ["==", ["get", "kind"], "motorway"],
          layout: { "line-cap": "round", "line-join": "round" },
          paint: {
            "line-color": p.motorway,
            "line-width": ["interpolate", ["linear"], ["zoom"], 7, 2.2, 14, 8],
          },
        },
        {
          id: "railways",
          type: "line",
          source: "shortbread",
          "source-layer": "streets",
          filter: ["==", ["get", "rail"], true],
          paint: {
            "line-color": p.rail,
            "line-width": ["interpolate", ["linear"], ["zoom"], 9, 1, 14, 2.2],
            "line-dasharray": [3, 2],
          },
        },
        {
          id: "boundaries-admin",
          type: "line",
          source: "shortbread",
          "source-layer": "boundaries",
          filter: ["!=", ["get", "maritime"], true],
          paint: {
            "line-color": p.boundary,
            "line-width": ["match", ["get", "admin_level"], 2, 1.8, 4, 1.3, 0.9],
            "line-dasharray": [4, 2],
            "line-opacity": 0.75,
          },
        },
        {
          id: "water-labels",
          type: "symbol",
          source: "shortbread",
          "source-layer": "water_polygons_labels",
          minzoom: 9,
          layout: {
            "text-field": labelName,
            "text-font": ["Noto Sans Regular"],
            "text-size": ["interpolate", ["linear"], ["zoom"], 9, 11, 14, 14],
          },
          paint: {
            "text-color": p.textWater,
            "text-halo-color": p.halo,
            "text-halo-width": 1.5,
          },
        },
        {
          id: "street-labels",
          type: "symbol",
          source: "shortbread",
          "source-layer": "street_labels",
          minzoom: 12,
          layout: {
            "symbol-placement": "line",
            "text-field": labelName,
            "text-font": ["Noto Sans Regular"],
            "text-size": ["interpolate", ["linear"], ["zoom"], 12, 10, 14, 12.5],
          },
          paint: {
            "text-color": p.textSecondary,
            "text-halo-color": p.halo,
            "text-halo-width": 1.5,
          },
        },
        {
          id: "place-labels-minor",
          type: "symbol",
          source: "shortbread",
          "source-layer": "place_labels",
          filter: ["!", ["in", ["get", "kind"], ["literal", ["city", "town", "state"]]]],
          minzoom: 11,
          layout: {
            "text-field": labelName,
            "text-font": ["Noto Sans Regular"],
            "text-size": ["interpolate", ["linear"], ["zoom"], 11, 11, 14, 13.5],
            "text-anchor": "center",
          },
          paint: {
            "text-color": p.textSecondary,
            "text-halo-color": p.halo,
            "text-halo-width": 1.6,
          },
        },
        {
          id: "place-labels-major",
          type: "symbol",
          source: "shortbread",
          "source-layer": "place_labels",
          filter: ["in", ["get", "kind"], ["literal", ["city", "town"]]],
          minzoom: 7,
          layout: {
            "text-field": labelName,
            "text-font": ["Noto Sans Medium"],
            "text-size": ["interpolate", ["linear"], ["zoom"], 7, 12, 12, 16, 14, 18],
            "text-anchor": "center",
          },
          paint: {
            "text-color": p.textPrimary,
            "text-halo-color": p.halo,
            "text-halo-width": 2,
          },
        },
        { id: "suez-outline", type: "line", source: "suez-boundary",
          paint: { "line-color": p.boundary, "line-width": 2,
            "line-dasharray": [4, 2], "line-opacity": 0.8 } },
      ],
    };
  }

  function setStatus(state, text) {
    const badge = document.getElementById("mapStatusBadge");
    if (!badge) return;
    badge.dataset.state = state;
    badge.textContent = text;
  }

  function showLoading(visible) {
    const el = document.getElementById("mapLoadingState");
    if (el) el.classList.toggle("hidden", !visible);
  }

  function showError(title, detail) {
    showLoading(false);
    setStatus("error", "تعذّر التحميل");
    const box = document.getElementById("mapErrorState");
    const titleEl = document.getElementById("mapErrorTitle");
    const detailEl = document.getElementById("mapErrorDetail");
    if (titleEl && title) titleEl.textContent = title;
    if (detailEl && detail) detailEl.textContent = detail;
    if (box) box.classList.remove("hidden");
  }

  function hideError() {
    const box = document.getElementById("mapErrorState");
    if (box) box.classList.add("hidden");
  }

  function updateReadout() {
    if (!map) return;
    const zEl = document.getElementById("mapZoomReadout");
    const cEl = document.getElementById("mapCoordsReadout");
    if (zEl) zEl.textContent = "Z " + map.getZoom().toFixed(1);
    if (cEl) {
      const c = map.getCenter();
      cEl.textContent = c.lat.toFixed(4) + ", " + c.lng.toFixed(4);
    }
  }

  function resetToGovernorate() {
    if (!map) return;
    map.fitBounds(SUEZ_BOUNDS, { padding: 20, duration: 400 });
  }

  function normalizeSearch(value) {
    return String(value || "").toLocaleLowerCase("ar")
      .replace(/[\u064b-\u065f\u0670]/g, "")
      .replace(/[أإآ]/g, "ا").replace(/ى/g, "ي").replace(/ة/g, "ه").trim();
  }

  function panelMessage(text, error) {
    const el = document.getElementById("mapPanelMessage");
    if (!el) return;
    el.textContent = text || "";
    el.dataset.state = error ? "error" : "info";
    el.classList.toggle("hidden", !text);
  }

  function showPlacesPanel(visible) {
    document.getElementById("mapPlacesPanel")?.classList.toggle("hidden", !visible);
    document.getElementById("mapPlacesBtn")?.setAttribute("aria-expanded", String(visible));
    if (visible) document.getElementById("mapSearchInput")?.focus();
  }

  function makeButton(label, handler, primary) {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "btn btn-sm" + (primary ? " primary" : "");
    button.textContent = label;
    button.addEventListener("click", handler);
    return button;
  }

  function makePlaceRow(name, detail, actions) {
    const row = document.createElement("article");
    row.className = "map-place-row";
    const title = document.createElement("span");
    title.className = "map-place-name";
    title.textContent = name;
    const sub = document.createElement("span");
    sub.className = "map-place-detail";
    sub.textContent = detail;
    const buttons = document.createElement("div");
    buttons.className = "map-place-actions";
    actions.forEach(function (action) {
      buttons.appendChild(makeButton(action[0], action[1], action[2]));
    });
    row.append(title, sub, buttons);
    return row;
  }

  function focusPoint(point) {
    if (!map || point.lat == null || point.lon == null) return;
    showPlacesPanel(false);
    if (selectedMarker) selectedMarker.remove();
    const marker = document.createElement("span");
    marker.className = "map-selected-pin";
    marker.setAttribute("aria-label", "المكان المحدد: " + point.name);
    marker.title = point.name;
    const label = document.createElement("span");
    label.className = "map-selected-label";
    label.textContent = point.name;
    marker.appendChild(label);
    selectedMarker = new window.maplibregl.Marker({ element: marker, anchor: "center" })
      .setLngLat([point.lon, point.lat]).addTo(map);
    map.flyTo({ center: [point.lon, point.lat], zoom: 15, essential: true, duration: 500 });
  }

  function activeCategory() {
    return document.getElementById("mapCategoryFilter")?.value || "";
  }

  function filteredPlaces() {
    const category = activeCategory();
    return category ? placeIndex.filter(function (entry) { return entry.category === category; }) : placeIndex;
  }

  function placeFeatureCollection() {
    return { type: "FeatureCollection", features: filteredPlaces().map(function (entry) {
      return { type: "Feature", geometry: { type: "Point", coordinates: [entry.lon, entry.lat] },
        properties: { id: entry.id, name: entry.name, category: entry.category,
          kind: entry.kind, source: entry.source, originalGeometry: entry.geometry,
          named: entry.named ? 1 : 0 } };
    }) };
  }

  function renderPlaceLayers() {
    if (!map || !map.isStyleLoaded()) return;
    const data = placeFeatureCollection();
    const existing = map.getSource("offline-places");
    if (existing) {
      existing.setData(data);
      return;
    }
    const p = PALETTES[currentTheme()] || PALETTES.light;
    map.addSource("offline-places", { type: "geojson", data: data,
      cluster: true, clusterMaxZoom: 12, clusterRadius: 44 });
    map.addLayer({ id: "place-clusters", type: "circle", source: "offline-places",
      filter: ["has", "point_count"],
      paint: { "circle-color": p.textWater, "circle-radius": ["step", ["get", "point_count"], 16, 25, 20, 100, 25],
        "circle-stroke-color": p.halo, "circle-stroke-width": 2 } });
    map.addLayer({ id: "place-cluster-count", type: "symbol", source: "offline-places",
      filter: ["has", "point_count"],
      layout: { "text-field": ["get", "point_count_abbreviated"], "text-font": ["Noto Sans Medium"],
        "text-size": 12, "text-allow-overlap": true },
      paint: { "text-color": "#ffffff" } });
    map.addLayer({ id: "place-points", type: "circle", source: "offline-places",
      filter: ["!", ["has", "point_count"]],
      paint: { "circle-color": p.textWater, "circle-radius": ["interpolate", ["linear"], ["zoom"], 12, 4, 15, 6],
        "circle-stroke-color": p.halo, "circle-stroke-width": 1.5 } });
    map.addLayer({ id: "place-labels", type: "symbol", source: "offline-places", minzoom: 14,
      filter: ["all", ["!", ["has", "point_count"]], ["==", ["get", "named"], 1]],
      layout: { "text-field": ["get", "name"], "text-font": ["Noto Sans Regular"],
        "text-size": 11, "text-offset": [0, 1.15], "text-anchor": "top" },
      paint: { "text-color": p.textPrimary, "text-halo-color": p.halo,
        "text-halo-width": 1.5 } });
  }

  function updateCategories() {
    const select = document.getElementById("mapCategoryFilter");
    if (!select) return;
    const selected = select.value;
    select.replaceChildren(new Option("كل الأنواع", ""));
    Array.from(new Set(placeIndex.map(function (entry) { return entry.category; })))
      .sort(function (a, b) { return a.localeCompare(b, "ar"); })
      .forEach(function (category) { select.add(new Option(category, category)); });
    select.value = selected;
  }

  function renderPlaceLists() {
    const saved = document.getElementById("mapSavedList");
    const results = document.getElementById("mapSearchResults");
    const help = document.getElementById("mapSearchHelp");
    const more = document.getElementById("mapMoreResultsBtn");
    if (!saved || !results) return;
    saved.replaceChildren();
    results.replaceChildren();
    const query = normalizeSearch(document.getElementById("mapSearchInput")?.value);
    const visibleSaved = savedLocations.filter(function (entry) {
      return !query || normalizeSearch(entry.name + " " + entry.address).includes(query);
    });
    if (!visibleSaved.length) {
      const empty = document.createElement("p");
      empty.className = "map-panel-help";
      empty.textContent = query ? "لا توجد مواقع محفوظة بهذا الاسم." : "لم تحفظ أي مواقع بعد. اختر «إضافة نقطة» ثم اضغط مكانها على الخريطة.";
      saved.appendChild(empty);
    }
    visibleSaved.forEach(function (entry) {
      const placed = entry.lat != null && entry.lon != null;
      saved.appendChild(makePlaceRow(entry.name,
        entry.address + (placed ? " — " + entry.category : " — بحاجة لتحديد النقطة"),
        [placed ? ["انتقل", function () { focusPoint(entry); }, true]
          : ["حدد النقطة", function () { startPicking(entry); }, true],
        ["تعديل", function () { openLocationForm(entry); }],
        ["حذف", function () { removeLocation(entry); }]]));
    });
    if (!query) {
      if (help) help.textContent = "اكتب اسمًا للبحث في " + filteredPlaces().length + " مكانًا محفوظًا محليًا. انقر مجموعة على الخريطة لفتحها.";
      if (more) more.classList.add("hidden");
      return;
    }
    const matched = filteredPlaces().filter(function (entry) {
      return normalizeSearch((entry.names || [entry.name]).join(" ") + " " + entry.category + " " + entry.kind).includes(query);
    });
    if (help) help.textContent = matched.length ?
      "نتائج محلية: " + matched.length + "؛ المعروض " + Math.min(visibleResultLimit, matched.length) + "." :
      "لم يُعثر على معلم بهذا الاسم في النسخة المحلية.";
    matched.slice(0, visibleResultLimit).forEach(function (entry) {
      results.appendChild(makePlaceRow(entry.name, entry.category + " — " + entry.source +
        (entry.named ? "" : " — غير مسمى في المصدر") +
        (["way", "relation"].includes(entry.geometry) ? " — النقطة وسطية تقريبية" : ""),
        [["انتقل", function () { focusPoint(entry); }, true],
         ["حفظ", function () { openLocationForm(null, entry); }]]));
    });
    if (more) more.classList.toggle("hidden", matched.length <= visibleResultLimit);
  }

  function syncSavedMarkers() {
    savedMarkers.forEach(function (marker) { marker.remove(); });
    savedMarkers = [];
    if (!map || !map.isStyleLoaded()) return;
    savedLocations.forEach(function (entry) {
      if (entry.lat == null || entry.lon == null) return;
      const el = document.createElement("button");
      el.type = "button";
      el.className = "map-saved-pin";
      el.setAttribute("aria-label", "الموقع المحفوظ: " + entry.name);
      el.title = entry.name;
      el.addEventListener("click", function (event) {
        event.stopPropagation();
        showPlacesPanel(true);
        document.getElementById("mapSearchInput").value = entry.name;
        renderPlaceLists();
      });
      savedMarkers.push(new window.maplibregl.Marker({ element: el, anchor: "center" })
        .setLngLat([entry.lon, entry.lat]).addTo(map));
    });
  }

  async function loadLocations() {
    const url = document.getElementById("suezMap")?.dataset.locationsUrl;
    if (!url) return;
    try {
      const res = await fetch(url, { credentials: "same-origin" });
      if (!res.ok) throw new Error("HTTP " + res.status);
      const payload = await res.json();
      savedLocations = Array.isArray(payload.locations) ? payload.locations : [];
      locationsRevision = payload.revision || "";
      renderPlaceLists();
      syncSavedMarkers();
    } catch (err) {
      panelMessage("تعذّر تحميل المواقع المحفوظة من الخادم المحلي.", true);
    }
  }

  async function loadPlaceIndex() {
    const url = document.getElementById("suezMap")?.dataset.placesUrl;
    if (!url) return;
    try {
      const res = await fetch(url, { credentials: "same-origin" });
      if (!res.ok) throw new Error("HTTP " + res.status);
      const payload = await res.json();
      placeIndex = Array.isArray(payload.places) ? payload.places : [];
      updateCategories();
      renderPlaceLayers();
      renderPlaceLists();
    } catch (err) {
      panelMessage("فهرس المعالم المحلية غير متاح؛ يمكنك متابعة إضافة المواقع يدويًا.", true);
    }
  }

  function openLocationForm(entry, point) {
    editingId = entry?.id || null;
    pendingPoint = point ? { lat: point.lat, lon: point.lon } :
      entry?.lat != null && entry?.lon != null ? { lat: entry.lat, lon: entry.lon } : null;
    document.getElementById("mapLocationName").value = entry?.name || point?.name || "";
    document.getElementById("mapLocationAddress").value = entry?.address || "";
    const serviceCategories = ["صحة", "تعليم", "خدمات عامة", "خدمات", "ديني", "مال", "مواصلات"];
    const suggestedCategory = point?.category === "إدارة" ? "إدارة" :
      serviceCategories.includes(point?.category) ? "خدمة" : "معلم";
    document.getElementById("mapLocationCategory").value = entry?.category || suggestedCategory;
    document.getElementById("mapFormTitle").textContent = editingId ? "تعديل موقع محفوظ" : "حفظ موقع جديد";
    document.getElementById("mapFormPoint").textContent = pendingPoint ?
      "النقطة: " + pendingPoint.lat.toFixed(6) + "، " + pendingPoint.lon.toFixed(6) +
      (point && ["way", "relation"].includes(point.geometry) ? " — وسطية تقريبية؛ تحقق منها ميدانيًا." : "") +
      (point?.source === "Overture Maps" ? " — مصدر إضافي؛ تحقق من الموضع ميدانيًا." : "") :
      "لم تُحدد نقطة بعد. يمكنك حفظ عنوان إدارة قوات الأمن ثم تحديد النقطة لاحقًا.";
    document.getElementById("mapLocationForm").classList.remove("hidden");
    showPlacesPanel(true);
    document.getElementById("mapLocationName").focus();
  }

  function closeLocationForm() {
    document.getElementById("mapLocationForm")?.classList.add("hidden");
    editingId = null;
    pendingPoint = null;
    formDraft = null;
  }

  function startPicking(entry) {
    if (!document.getElementById("mapLocationForm")?.classList.contains("hidden")) {
      formDraft = {
        name: document.getElementById("mapLocationName").value,
        address: document.getElementById("mapLocationAddress").value,
        category: document.getElementById("mapLocationCategory").value,
      };
    }
    editingId = entry?.id || editingId || null;
    pickingPoint = true;
    showPlacesPanel(false);
    document.querySelector(".map-stage")?.classList.add("is-picking");
    setStatus("loading", "اضغط نقطة الموقع على الخريطة");
  }

  function stopPicking() {
    pickingPoint = false;
    document.querySelector(".map-stage")?.classList.remove("is-picking");
    setStatus("ready", "أوفلاين بالكامل");
  }

  async function writeLocation(method, url, body) {
    const res = await fetch(url, { method: method, credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-Requested-With": "fetch" },
      body: JSON.stringify({ ...body, revision: locationsRevision }) });
    const payload = await res.json();
    if (!res.ok) {
      if (res.status === 409) await loadLocations();
      throw new Error(payload.error || "تعذّر حفظ التغيير.");
    }
    await loadLocations();
    return payload;
  }

  async function removeLocation(entry) {
    if (!window.confirm("حذف الموقع «" + entry.name + "» من القائمة؟")) return;
    try {
      const base = document.getElementById("suezMap").dataset.locationsUrl;
      await writeLocation("DELETE", base + "/" + encodeURIComponent(entry.id), {});
      panelMessage("حُذف الموقع من القائمة.", false);
      closeLocationForm();
    } catch (err) {
      panelMessage(err.message, true);
    }
  }

  async function submitLocation(event) {
    event.preventDefault();
    if (!pendingPoint && !editingId) {
      panelMessage("اختر نقطة على الخريطة قبل الحفظ.", true);
      return;
    }
    const base = document.getElementById("suezMap").dataset.locationsUrl;
    const body = { name: document.getElementById("mapLocationName").value,
      address: document.getElementById("mapLocationAddress").value,
      category: document.getElementById("mapLocationCategory").value };
    if (pendingPoint) {
      body.lat = pendingPoint.lat;
      body.lon = pendingPoint.lon;
    }
    try {
      const url = editingId ? base + "/" + encodeURIComponent(editingId) : base;
      const response = await writeLocation(editingId ? "PATCH" : "POST", url, body);
      closeLocationForm();
      panelMessage("تم حفظ الموقع داخل بيانات النظام.", false);
      if (response.location?.lat != null) focusPoint(response.location);
    } catch (err) {
      panelMessage(err.message, true);
    }
  }

  function showMapFeature(feature) {
    const props = feature.properties || {};
    const name = props.name;
    if (!name || feature.geometry?.type !== "Point") return;
    const point = { name: name, category: props.category || "معلم", lon: feature.geometry.coordinates[0],
      lat: feature.geometry.coordinates[1], geometry: props.originalGeometry, source: props.source };
    const content = document.createElement("div");
    content.className = "map-feature-popup";
    const title = document.createElement("strong");
    title.textContent = name;
    content.appendChild(title);
    if (["way", "relation"].includes(props.originalGeometry)) {
      const note = document.createElement("small");
      note.textContent = "نقطة تقريبية داخل مساحة المعلم؛ تحقق منها قبل الاستخدام الميداني.";
      content.appendChild(note);
    }
    if (props.source === "Overture Maps") {
      const note = document.createElement("small");
      note.textContent = "مصدر إضافي؛ تحقق من موضعه قبل الاستخدام الميداني.";
      content.appendChild(note);
    }
    content.appendChild(makeButton("حفظ الموقع", function () {
      popup.remove();
      openLocationForm(null, point);
    }, true));
    const popup = new window.maplibregl.Popup({ closeButton: true, maxWidth: "240px" })
      .setLngLat([point.lon, point.lat]).setDOMContent(content).addTo(map);
  }

  function handleMapClick(event) {
    if (pickingPoint) {
      const point = { lat: event.lngLat.lat, lon: event.lngLat.lng };
      stopPicking();
      const entry = savedLocations.find(function (item) { return item.id === editingId; });
      openLocationForm(entry || null, point);
      if (formDraft) {
        document.getElementById("mapLocationName").value = formDraft.name;
        document.getElementById("mapLocationAddress").value = formDraft.address;
        document.getElementById("mapLocationCategory").value = formDraft.category;
        formDraft = null;
      }
      return;
    }
    const clusters = map.getLayer("place-clusters") ?
      map.queryRenderedFeatures(event.point, { layers: ["place-clusters"] }) : [];
    if (clusters.length) {
      const cluster = clusters[0];
      map.getSource("offline-places").getClusterExpansionZoom(cluster.properties.cluster_id)
        .then(function (zoom) {
          map.easeTo({ center: cluster.geometry.coordinates, zoom: zoom, duration: 350 });
        });
      return;
    }
    const features = map.getLayer("place-points") ?
      map.queryRenderedFeatures(event.point, { layers: ["place-points"] }) : [];
    if (features.length) showMapFeature(features[0]);
  }

  function syncFullscreenButton() {
    const active = document.fullscreenElement === document.getElementById("mapShell");
    const button = document.getElementById("mapFullscreenBtn");
    if (button) {
      button.setAttribute("aria-pressed", String(active));
      button.setAttribute("aria-label", active ? "الخروج من ملء الشاشة" : "ملء الشاشة");
      button.title = active ? "الخروج من ملء الشاشة" : "ملء الشاشة";
    }
    const label = document.getElementById("mapFullscreenLabel");
    if (label) label.textContent = active ? "خروج" : "ملء الشاشة";
    requestAnimationFrame(function () { if (map) map.resize(); });
  }

  async function initMap() {
    const container = document.getElementById("suezMap");
    if (!container) return;

    hideError();
    showLoading(true);
    setStatus("loading", "جاري التحميل…");

    if (typeof window.maplibregl === "undefined") {
      showError("مكتبة الخريطة المحلية غير متاحة", "تعذّر تحميل ملفات MapLibre المحفوظة محليًا.");
      return;
    }

    const infoUrl = container.dataset.infoUrl;
    const tilesUrl = container.dataset.tilesUrl;
    const glyphsUrl = container.dataset.glyphsUrl;
    const boundaryUrl = container.dataset.boundaryUrl;
    const rtlUrl = container.dataset.rtlPluginUrl;

    try {
      const infoRes = await fetch(infoUrl, { credentials: "same-origin" });
      if (!infoRes.ok) {
        showError("تعذّر الاتصال بخدمة الخريطة المحلية", "الخادم المحلي أرجع رمز خطأ (" + infoRes.status + ").");
        return;
      }
      const info = await infoRes.json();
      if (!info.available) {
        showError("حزمة خريطة السويس غير موجودة", "ملف الشرائح المحلي غير متوفر على الخادم.");
        return;
      }
    } catch (err) {
      showError("تعذّر التحقق من حزمة الخريطة المحلية", "تحقّق من تشغيل الخادم المحلي ثم أعد المحاولة.");
      return;
    }

    if (!rtlPluginLoaded && rtlUrl && typeof window.maplibregl.setRTLTextPlugin === "function") {
      try {
        window.maplibregl.setRTLTextPlugin(toAbsUrl(rtlUrl), false);
        rtlPluginLoaded = true;
      } catch (err) {
        // إذا كان مسجّلًا بالفعل نتجاهل الخطأ
        rtlPluginLoaded = true;
      }
    }

    if (map) {
      map.remove();
      map = null;
      if (selectedMarker) selectedMarker.remove();
      selectedMarker = null;
    }

    try {
      map = new window.maplibregl.Map({
        container: container,
        style: buildStyle(currentTheme(), tilesUrl, glyphsUrl, boundaryUrl),
        center: SUEZ_CENTER,
        zoom: 9,
        minZoom: 7,
        maxZoom: 16,
        maxBounds: PAN_BOUNDS,
        attributionControl: false,
        dragRotate: false,
        pitchWithRotate: false,
      });
    } catch (err) {
      showError("تعذّر تشغيل محرك عرض الخريطة", "قد لا يدعم المتصفح رسوميات WebGL المطلوبة لعرض الشرائح المتجهة.");
      return;
    }

    map.addControl(new window.maplibregl.ScaleControl({ maxWidth: 120, unit: "metric" }), "bottom-left");

    map.on("load", function () {
      applyThemePaint(map, currentTheme());
      map.fitBounds(SUEZ_BOUNDS, { padding: 20, duration: 0 });
      updateReadout();
      showLoading(false);
      setStatus("ready", "أوفلاين بالكامل");
      loadLocations();
      loadPlaceIndex();
    });

    map.on("move", updateReadout);
    map.on("zoom", updateReadout);
    map.on("click", handleMapClick);

    let tileErrors = 0;
    map.on("error", function (e) {
      const msg = (e && e.error && e.error.message) || "";
      if (/Failed to fetch|NetworkError|503|500/i.test(msg)) {
        tileErrors += 1;
        if (tileErrors >= 3) {
          showError("تعذّر تحميل شرائح الخريطة المحلية", "تحقّق من سلامة ملف الشرائح المحلي على الخادم.");
        }
      }
    });
  }

  document.addEventListener("themechange", function (ev) {
    if (!map) return;
    const nextTheme = (ev && ev.detail && ev.detail.theme) || currentTheme();
    applyThemePaint(map, nextTheme);
  });

  document.getElementById("mapZoomInBtn")?.addEventListener("click", function () {
    if (map) map.zoomIn({ duration: 250 });
  });
  document.getElementById("mapZoomOutBtn")?.addEventListener("click", function () {
    if (map) map.zoomOut({ duration: 250 });
  });
  document.getElementById("mapResetBtn")?.addEventListener("click", resetToGovernorate);
  document.getElementById("mapRetryBtn")?.addEventListener("click", initMap);
  document.getElementById("mapPlacesBtn")?.addEventListener("click", function () {
    const panel = document.getElementById("mapPlacesPanel");
    showPlacesPanel(panel.classList.contains("hidden"));
  });
  document.getElementById("mapClosePanelBtn")?.addEventListener("click", function () {
    showPlacesPanel(false);
  });
  document.getElementById("mapSearchInput")?.addEventListener("input", function () {
    visibleResultLimit = 30;
    renderPlaceLists();
  });
  document.getElementById("mapCategoryFilter")?.addEventListener("change", function () {
    visibleResultLimit = 30;
    renderPlaceLayers();
    renderPlaceLists();
  });
  document.getElementById("mapMoreResultsBtn")?.addEventListener("click", function () {
    visibleResultLimit += 30;
    renderPlaceLists();
  });
  document.getElementById("mapAddPointBtn")?.addEventListener("click", function () {
    closeLocationForm();
    startPicking(null);
  });
  document.getElementById("mapCancelFormBtn")?.addEventListener("click", closeLocationForm);
  document.getElementById("mapChangePointBtn")?.addEventListener("click", function () {
    const entry = savedLocations.find(function (item) { return item.id === editingId; });
    startPicking(entry || null);
  });
  document.getElementById("mapLocationForm")?.addEventListener("submit", submitLocation);
  document.getElementById("mapFullscreenBtn")?.addEventListener("click", async function () {
    const shell = document.getElementById("mapShell");
    try {
      if (document.fullscreenElement === shell) await document.exitFullscreen();
      else if (shell.requestFullscreen) await shell.requestFullscreen();
      else throw new Error("unsupported");
    } catch (err) {
      showPlacesPanel(true);
      panelMessage("المتصفح لا يسمح بملء الشاشة. يمكنك الاستمرار في العرض العادي.", true);
    }
  });
  document.addEventListener("fullscreenchange", syncFullscreenButton);
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && pickingPoint) {
      stopPicking();
      showPlacesPanel(true);
    }
  });

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initMap);
  } else {
    initMap();
  }
})();
