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

  function buildStyle(theme, tilesUrl, glyphsUrl) {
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
          bounds: [31.832933259, 28.946099521, 32.853332288, 30.271140259],
        },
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
    }

    try {
      map = new window.maplibregl.Map({
        container: container,
        style: buildStyle(currentTheme(), tilesUrl, glyphsUrl),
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
    });

    map.on("move", updateReadout);
    map.on("zoom", updateReadout);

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

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initMap);
  } else {
    initMap();
  }
})();
