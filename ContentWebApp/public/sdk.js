(function () {
  "use strict";

  if (window.__translationSdkInitialized) return;
  window.__translationSdkInitialized = true;

  var LANGUAGES = {};
  var DEFAULT_LANG = "en";
  var LANG_STORAGE_KEY = "translationSdk.lang";
  var DEFAULT_EXTRACT_DEBOUNCE_MS = 800;
  var DEFAULT_EXTRACT_CHUNK_SIZE = 500;
  var DEFAULT_FETCH_TIMEOUT_MS = 20000;
  var MAX_TEXT_LENGTH = 5000;
  var SKIP_TAGS = { SCRIPT: 1, STYLE: 1, NOSCRIPT: 1, TITLE: 1 };
  var ATTR_NAMES = ["placeholder", "aria-label", "title", "alt", "aria-placeholder", "value"];

  var CURRENT_SCRIPT = document.currentScript;
  var SITE_ID = CURRENT_SCRIPT.getAttribute("data-site-id");
  var API_BASE = CURRENT_SCRIPT.getAttribute("data-api-base");

  // Tunables the embedding site can override on the script tag, e.g.
  // <script src=".../sdk.js" data-fetch-timeout-ms="30000" data-extract-chunk-size="250" ...>
  // Only a plain whole number of milliseconds/items is accepted. Anything else (missing, "20s", "1e3",
  // "10foo", "2.5", negative or zero) falls back to the default, so a typo cannot silently become a tiny value.
  function readPositiveInt(attr, fallback) {
    var raw = (CURRENT_SCRIPT.getAttribute(attr) || "").trim();
    if (!/^\d+$/.test(raw)) return fallback;
    var n = parseInt(raw, 10);
    return n > 0 ? n : fallback;
  }
  var EXTRACT_DEBOUNCE_MS = readPositiveInt("data-extract-debounce-ms", DEFAULT_EXTRACT_DEBOUNCE_MS);
  var EXTRACT_CHUNK_SIZE = readPositiveInt("data-extract-chunk-size", DEFAULT_EXTRACT_CHUNK_SIZE);
  var FETCH_TIMEOUT_MS = readPositiveInt("data-fetch-timeout-ms", DEFAULT_FETCH_TIMEOUT_MS);

  // data-show-widget="false" (also "0", "no", "off", "hidden") hides the language dropdown. The SDK keeps
  // working: the language already saved for the visitor is still applied. Anything else shows it.
  var SHOW_WIDGET = !/^(false|0|no|off|hidden)$/i.test((CURRENT_SCRIPT.getAttribute("data-show-widget") || "").trim());

  var registry = new Map();
  var pendingKeys = new Map();
  var extractTimer = null;

  function fetchWithTimeout(url, options) {
    var controller = new AbortController();
    var timer = setTimeout(function () { controller.abort(); }, FETCH_TIMEOUT_MS);
    return fetch(url, Object.assign({}, options, { signal: controller.signal })).finally(function () {
      clearTimeout(timer);
    });
  }

  function getDescriptors(key) {
    var descriptors = registry.get(key);
    if (!descriptors) {
      descriptors = [];
      registry.set(key, descriptors);
    }
    return descriptors;
  }

  function currentRoute() {
    return window.location.pathname;
  }

  function currentLang() {
    return localStorage.getItem(LANG_STORAGE_KEY) || DEFAULT_LANG;
  }

  function setCurrentLang(lang) {
    localStorage.setItem(LANG_STORAGE_KEY, lang);
  }

  function hashText(text) {
    var hash = 0;
    for (var i = 0; i < text.length; i++) {
      hash = (hash << 5) - hash + text.charCodeAt(i);
      hash |= 0;
    }
    return "t" + Math.abs(hash).toString(36);
  }

  function isTranslatable(text) {
    var trimmed = text.trim();
    if (!trimmed) return false;
    return !/^[\d\s.,%$₹-]+$/.test(trimmed);
  }

  function isDisplayed(el) {
    for (var e = el; e; e = e.parentElement) {
      if (window.getComputedStyle(e).display === "none") return false;
    }
    return true;
  }

  function isSkippableElement(el) {
    if (!el) return false;
    if (SKIP_TAGS[el.tagName]) return true;
    if (!isDisplayed(el)) return true;
    if (el.closest("[data-no-translate]")) return true;
    if (el.closest("#translation-sdk-widget")) return true;
    return false;
  }

  function isValueAttrTranslatable(el) {
    if (el.tagName !== "INPUT") return false;
    var t = (el.getAttribute("type") || "text").toLowerCase();
    return t === "button" || t === "submit" || t === "reset";
  }

  function registerNode(node) {
    var text = node.textContent;
    if (!isTranslatable(text)) return false;
    if (isSkippableElement(node.parentElement)) return false;
    if (node.__translationOriginal !== undefined && node.textContent !== node.__translationOriginal) return false;
    if (node.__translationSelfWrite) return false;

    var key = hashText(text.trim());
    if (node.__translationOriginal === undefined) node.__translationOriginal = text;

    var descriptors = getDescriptors(key);
    var alreadyRegistered = descriptors.some(function (d) {
      return d.kind === "text" && d.node === node;
    });
    if (alreadyRegistered) return false;
    descriptors.push({ kind: "text", node: node });
    pendingKeys.set(key, text.trim());
    scheduleExtractFlush();
    return true;
  }

  function registerAttr(el, attr) {
    var text = el.getAttribute(attr);
    if (!isTranslatable(text)) return;
    if (isSkippableElement(el)) return;

    if (!el.__translationRegisteredAttrs) el.__translationRegisteredAttrs = {};
    if (el.__translationRegisteredAttrs[attr] !== undefined) return;

    var trimmed = text.trim();
    var key = hashText(trimmed);

    el.__translationRegisteredAttrs[attr] = text;

    var descriptors = getDescriptors(key);
    descriptors.push({ kind: "attr", el: el, attr: attr });
    pendingKeys.set(key, trimmed);
    scheduleExtractFlush();
  }

  function walkAttributes(root) {
    var elements = root.nodeType === Node.ELEMENT_NODE ? [root] : [];
    elements = elements.concat(Array.prototype.slice.call(root.querySelectorAll("*")));
    elements.forEach(function (el) {
      if (isSkippableElement(el)) return;
      ATTR_NAMES.forEach(function (attr) {
        if (!el.hasAttribute(attr)) return;
        if (attr === "value" && !isValueAttrTranslatable(el)) return;
        registerAttr(el, attr);
      });
    });
  }

  function walk(root) {
    var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null);
    var node;
    while ((node = walker.nextNode())) registerNode(node);
    walkAttributes(root);
  }

  function scheduleExtractFlush() {
    clearTimeout(extractTimer);
    extractTimer = setTimeout(flushExtracted, EXTRACT_DEBOUNCE_MS);
  }

  async function flushExtracted() {
    clearTimeout(extractTimer);
    extractTimer = null;
    if (pendingKeys.size === 0) return;

    var route = currentRoute();
    var items = [];
    pendingKeys.forEach(function (text, key) {
      if (text.length > MAX_TEXT_LENGTH) {
        console.warn("translation-sdk: skipped text over limit", key, text.length);
      } else {
        items.push({ key: key, text: text, route: route });
      }
    });
    pendingKeys.clear();

    var requests = [];
    for (var i = 0; i < items.length; i += EXTRACT_CHUNK_SIZE) {
      var chunk = items.slice(i, i + EXTRACT_CHUNK_SIZE);
      requests.push(
        fetchWithTimeout(API_BASE + "/translations/extract", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ site_id: SITE_ID, items: chunk }),
        }).catch(function (err) {
          console.warn("translation-sdk: extract request failed, will retry on next change", err);
        })
      );
    }
    await Promise.all(requests);
  }

  var applyInFlight = false;
  var applyPendingLang = null;

  async function applyTranslations(lang) {
    if (applyInFlight) {
      applyPendingLang = lang;
      return;
    }
    applyInFlight = true;
    try {
      await runApplyTranslations(lang);
    } finally {
      applyInFlight = false;
    }
    if (applyPendingLang !== null) {
      var next = applyPendingLang;
      applyPendingLang = null;
      applyTranslations(next);
    }
  }

  async function runApplyTranslations(lang) {
    var route = currentRoute();
    if (lang === DEFAULT_LANG) {
      registry.forEach(function (descriptors) {
        applyValues(descriptors, function (d) {
          return d.kind === "attr" ? d.el.__translationRegisteredAttrs[d.attr] : d.node.__translationOriginal;
        });
      });
      return;
    }

    await flushExtracted();
    var url =
      API_BASE +
      "/translations?site_id=" + encodeURIComponent(SITE_ID) +
      "&route=" + encodeURIComponent(route) +
      "&lang=" + encodeURIComponent(lang);
    try {
      var r = await fetchWithTimeout(url, {});
      var translations = await r.json();
      swapText(translations);
    } catch (err) {
      console.warn("translation-sdk: /translations request errored, skipping apply", err);
    }
  }

  function applyValues(descriptors, getValue) {
    descriptors.forEach(function (d) {
      var value = getValue(d);
      if (value === undefined) return;
      if (d.kind === "attr") {
        if (d.el.getAttribute(d.attr) === value) return;
        d.el.setAttribute(d.attr, value);
      } else {
        d.node.__translationApplied = value;
        if (d.node.textContent === value) return;
        d.node.__translationSelfWrite = true;
        d.node.textContent = value;
      }
    });
  }

  function swapText(translations) {
    Object.keys(translations).forEach(function (key) {
      var descriptors = registry.get(key);
      if (!descriptors) return;
      applyValues(descriptors, function () {
        return translations[key];
      });
    });
  }

  function createWidget() {
    var widget = document.createElement("div");
    widget.id = "translation-sdk-widget";
    widget.setAttribute("data-no-translate", "true");
    widget.style.cssText =
      "position:fixed;bottom:16px;right:16px;z-index:2147483647;font-family:sans-serif;";

    var select = document.createElement("select");
    select.style.cssText =
      "padding:8px 12px;border-radius:6px;border:1px solid #ccc;background:#fff;box-shadow:0 2px 8px rgba(0,0,0,.15);cursor:pointer;";
    Object.keys(LANGUAGES).forEach(function (code) {
      var opt = document.createElement("option");
      opt.value = code;
      opt.textContent = LANGUAGES[code];
      select.appendChild(opt);
    });
    select.value = currentLang();
    select.addEventListener("change", function () {
      var lang = select.value;
      setCurrentLang(lang);
      applyTranslations(lang);
    });

    widget.appendChild(select);
    document.body.appendChild(widget);
  }

  function observeMutations() {
    var observer = new MutationObserver(function (mutations) {
      var newRoots = [];
      var changedTextNodes = [];
      var reappliedBareText = false;

      mutations.forEach(function (m) {
        if (m.type === "childList") {
          m.addedNodes.forEach(function (n) {
            if (n.nodeType === Node.TEXT_NODE) {
              if (registerNode(n)) reappliedBareText = true;
            } else if (n.nodeType === Node.ELEMENT_NODE) {
              newRoots.push(n);
            }
          });
        } else if (m.type === "characterData") {
          var node = m.target;
          if (
            node.__translationApplied !== undefined &&
            node.textContent === node.__translationApplied
          ) {
            node.__translationSelfWrite = false;
            return;
          }
          if (node.__translationSelfWrite) {
            node.__translationSelfWrite = false;
            return;
          }
          node.__translationOriginal = undefined;
          changedTextNodes.push(node);
        } else if (m.type === "attributes") {
          var shown = isDisplayed(m.target);
          if (shown && !m.target.__translationWalked) newRoots.push(m.target);
          m.target.__translationWalked = shown;
        }
      });

      newRoots.forEach(walk);
      changedTextNodes.forEach(registerNode);

      var lang = currentLang();
      if (lang !== DEFAULT_LANG && (newRoots.length > 0 || changedTextNodes.length > 0 || reappliedBareText)) {
        applyTranslations(lang);
      }
    });
    observer.observe(document.body, {
      childList: true,
      subtree: true,
      characterData: true,
      characterDataOldValue: true,
      attributes: true,
      attributeFilter: ["style", "class", "hidden", "aria-hidden"],
    });
  }

  var lastRoute = null;
  var routeChangeTimer = null;

  function applyCurrentLangIfNeeded() {
    var lang = currentLang();
    if (lang !== DEFAULT_LANG) applyTranslations(lang);
  }

  function checkRouteChange() {
    routeChangeTimer = null;
    var route = currentRoute();
    if (route === lastRoute) return;
    lastRoute = route;

    walk(document.body);
    applyCurrentLangIfNeeded();
  }

  function scheduleRouteChangeCheck() {
    if (routeChangeTimer) return;
    routeChangeTimer = setTimeout(checkRouteChange, 50);
  }

  function patchHistoryMethod(name) {
    var original = window.history[name];
    window.history[name] = function () {
      var result = original.apply(this, arguments);
      scheduleRouteChangeCheck();
      return result;
    };
  }

  function observeRouteChanges() {
    lastRoute = currentRoute();

    patchHistoryMethod("pushState");
    patchHistoryMethod("replaceState");
    window.addEventListener("popstate", scheduleRouteChangeCheck);
    window.addEventListener("hashchange", scheduleRouteChangeCheck);
  }

  async function loadLanguages() {
    try {
      var r = await fetchWithTimeout(
        API_BASE + "/v1/languages?site_id=" + encodeURIComponent(SITE_ID),
        {}
      );
      var body = await r.json();
      var map = {};
      body.languages.forEach(function (lang) {
        map[lang.code] = lang.name;
      });
      return map;
    } catch (err) {
      console.warn("translation-sdk: failed to load languages, widget will be hidden", err);
      return {};
    }
  }

  async function init() {
    walk(document.body);
    observeMutations();
    observeRouteChanges();

    LANGUAGES = await loadLanguages();
    if (Object.keys(LANGUAGES).length > 0) {
      if (SHOW_WIDGET) createWidget();
      applyCurrentLangIfNeeded();
    }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
