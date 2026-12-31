/* Shared loading / empty / error state helpers. */
(function (global) {
  "use strict";

  function clear(node) {
    while (node && node.firstChild) node.removeChild(node.firstChild);
  }

  function el(tag, attrs, children) {
    var doc = (typeof document !== "undefined") ? document : (global.document || null);
    var node = doc ? doc.createElement(tag) : { tagName: tag, children: [], className: "", textContent: "" };
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        if (k === "class") node.className = attrs[k];
        else if (k === "text") node.textContent = attrs[k];
        else if (k.indexOf("on") === 0 && typeof attrs[k] === "function") {
          if (typeof node.addEventListener === "function") node.addEventListener(k.slice(2), attrs[k]);
          else node[k] = attrs[k];
        }
        else if (attrs[k] !== null && attrs[k] !== undefined) {
          if (typeof node.setAttribute === "function") node.setAttribute(k, attrs[k]);
          else node[k] = attrs[k];
        }
      });
    }
    (children || []).forEach(function (child) {
      if (child === null || child === undefined) return;
      if (typeof child === "string") {
        if (typeof document !== "undefined" && document.createTextNode) {
          node.appendChild(document.createTextNode(child));
        } else {
          node.textContent += child;
        }
      } else {
        node.appendChild(child);
      }
    });
    if (!doc) {
      if (!node.appendChild) node.appendChild = function (c) { this.children.push(c); };
      if (!node.removeChild) node.removeChild = function () {};
      if (node.firstChild === undefined) node.firstChild = null;
    }
    return node;
  }

  function renderLoading(container, text) {
    clear(container);
    container.appendChild(el("div", { class: "skeleton-stack", role: "status", "aria-label": text || "Loading..." }, [
      el("div", { class: "skeleton skeleton-line" }),
      el("div", { class: "skeleton skeleton-line short" }),
      el("span", { class: "sr-only", text: text || "Loading..." })
    ]));
    return container;
  }

  function renderEmpty(container, text) {
    clear(container);
    container.appendChild(el("p", { class: "meta", role: "status", text: text || "No data yet." }));
    return container;
  }

  function renderError(container, text, retryFn) {
    clear(container);
    container.appendChild(el("p", { class: "error", role: "status", text: text || "Could not load data." }));
    if (retryFn) {
      container.appendChild(el("button", { class: "small secondary", text: "Retry", onclick: retryFn }));
    }
    return container;
  }

  function load(container, fetcher, onSuccess, isEmpty, messages) {
    messages = messages || {};
    renderLoading(container, messages.loading || "Loading...");
    return fetcher().then(function (data) {
      if (isEmpty && isEmpty(data)) {
        renderEmpty(container, messages.empty || "No data yet.");
        return data;
      }
      clear(container);
      if (onSuccess) onSuccess(container, data);
      return data;
    }).catch(function (err) {
      renderError(container, (err && err.message) ? err.message : (messages.error || "Could not load data."), function () {
        load(container, fetcher, onSuccess, isEmpty, messages);
      });
      throw err;
    });
  }

  var api = {
    renderLoading: renderLoading,
    renderEmpty: renderEmpty,
    renderError: renderError,
    load: load
  };

  if (typeof module !== "undefined" && module.exports) module.exports = api;
  global.StateViews = api;
})(typeof window !== "undefined" ? window : globalThis);
