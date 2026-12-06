const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");

const source = fs.readFileSync("vkus/assets/marketplace_web/api.js", "utf8");

function boot({ storedSession = null, fetchImpl } = {}) {
  const values = new Map();
  if (storedSession) values.set("vkus.marketplace.auth.v1", JSON.stringify(storedSession));
  const localStorage = {
    getItem: key => values.has(key) ? values.get(key) : null,
    setItem: (key, value) => values.set(key, String(value)),
    removeItem: key => values.delete(key)
  };
  const window = {};
  const context = {
    window, localStorage, URLSearchParams, Date, Math, JSON, String, Number,
    Object, Error, Promise, fetch: fetchImpl || (async () => response(200, [])),
    console
  };
  vm.runInNewContext(source, context, { filename: "api.js" });
  return { invoke: window.marketplaceInvoke, values };
}

function response(status, data) {
  return {
    ok: status >= 200 && status < 300,
    status,
    text: async () => data === null ? "" : JSON.stringify(data)
  };
}

test("guest bootstrap reads active public listings", async () => {
  const calls = [];
  const app = boot({ fetchImpl: async (url, options) => {
    calls.push({ url: String(url), options });
    return response(200, []);
  }});
  const result = await app.invoke("marketplace_bootstrap");
  assert.equal(result.authenticated, false);
  assert.deepEqual(Array.from(result.listings), []);
  assert.match(calls[0].url, /marketplace_listings/);
  assert.equal(calls[0].options.method, undefined);
});


test("search sends region and city as prefix/suffix-safe PostgREST filters", async () => {
  let requestedUrl = "";
  const app = boot({ fetchImpl: async url => {
    requestedUrl = String(url);
    return response(200, []);
  }});
  await app.invoke("marketplace_search", {
    region: "Оренбургская область", city: "Орск", search: "ремонт"
  });
  const parsed = new URL(requestedUrl);
  assert.equal(parsed.searchParams.get("region"), "ilike.*Оренбургская область*");
  assert.equal(parsed.searchParams.get("city"), "ilike.*Орск*");
  assert.match(parsed.searchParams.get("or"), /region.ilike/);
});

test("signup stores a Supabase session and marketplace role", async () => {
  const app = boot({ fetchImpl: async (_url, options) => {
    assert.equal(options.method, "POST");
    const payload = JSON.parse(options.body);
    assert.equal(payload.data.marketplace_role, "Соискатель");
    return response(200, {
      access_token: "access-1", refresh_token: "refresh-1",
      expires_in: 3600, user: { id: "user-1", email: "test@example.com", user_metadata: { marketplace_role: "Соискатель" } }
    });
  }});
  const result = await app.invoke("marketplace_sign_up", {
    email: "test@example.com", password: "password-123", role: "Соискатель"
  });
  assert.equal(result.authenticated, true);
  assert.equal(result.role, "Соискатель");
  assert.ok(app.values.has("vkus.marketplace.auth.v1"));
});

test("create listing sends user JWT and validated listing fields", async () => {
  const storedSession = {
    access_token: "access-1", refresh_token: "refresh-1",
    expires_at: Math.floor(Date.now() / 1000) + 3600,
    user: { id: "user-1", user_metadata: { marketplace_role: "Рекламодатель" } }
  };
  const app = boot({ storedSession, fetchImpl: async (url, options) => {
    assert.match(String(url), /marketplace_listings/);
    assert.equal(options.method, "POST");
    assert.equal(options.headers.Authorization, "Bearer access-1");
    const payload = JSON.parse(options.body);
    assert.equal(payload.kind, "Ищу");
    assert.equal(payload.city, "Орск");
    assert.equal(payload.region, "Оренбургская область");
    assert.equal(payload.owner_id, "user-1");
    return response(201, [{ id: "listing-1", ...payload }]);
  }});
  const result = await app.invoke("marketplace_create_listing", { payload: {
    kind: "Ищу", category: "Услуги", title: "Нужен мастер",
    description: "Починить ноутбук", region: "Оренбургская область", city: "Орск", price: "1500"
  }});
  assert.equal(result.ok, true);
  assert.equal(result.listing.id, "listing-1");
});


test("response insert includes the authenticated sender ID", async () => {
  const storedSession = {
    access_token: "access-1", refresh_token: "refresh-1",
    expires_at: Math.floor(Date.now() / 1000) + 3600,
    user: { id: "sender-9", user_metadata: {} }
  };
  const app = boot({ storedSession, fetchImpl: async (url, options) => {
    assert.match(String(url), /marketplace_responses/);
    const payload = JSON.parse(options.body);
    assert.equal(payload.sender_id, "sender-9");
    assert.equal(payload.listing_id, "listing-5");
    return response(201, null);
  }});
  const result = await app.invoke("marketplace_respond", {
    listing_id: "listing-5", message: "Готов обсудить"
  });
  assert.equal(result.ok, true);
});

test("expired revoked session is cleared and guest bootstrap still works", async () => {
  const storedSession = {
    access_token: "expired", refresh_token: "revoked",
    expires_at: 1, user: { id: "user-1", user_metadata: {} }
  };
  const calls = [];
  const app = boot({ storedSession, fetchImpl: async (url, options) => {
    calls.push({ url: String(url), options });
    if (String(url).includes("grant_type=refresh_token")) {
      return response(401, { message: "Invalid Refresh Token" });
    }
    return response(200, []);
  }});
  const result = await app.invoke("marketplace_bootstrap");
  assert.equal(result.authenticated, false);
  assert.equal(result.error, "");
  assert.equal(calls.length, 2);
  assert.equal(calls[1].options.headers.Authorization.startsWith("Bearer sb_publishable_"), true);
  assert.equal(app.values.has("vkus.marketplace.auth.v1"), false);
});

test("Marketplace role gate keeps the supplied artwork and accessible role hotspots", () => {
  const html = fs.readFileSync("vkus/assets/marketplace_web/index.html", "utf8");
  const css = fs.readFileSync("vkus/assets/marketplace_web/role-gate.css", "utf8");
  const image = fs.statSync("vkus/assets/marketplace_web/role-gate.png");
  assert.match(html, /href="role-gate\.css"/);
  assert.match(html, /src="role-gate\.png"/);
  assert.match(html, /data-role="Соискатель"/);
  assert.match(html, /data-role="Рекламодатель"/);
  assert.match(css, /role-hotspot--applicant/);
  assert.match(css, /role-hotspot--advertiser/);
  assert.ok(image.size > 100000, "The original role artwork should be present as a local asset");
  const worker = fs.readFileSync("vkus/assets/marketplace_web/sw.js", "utf8");
  assert.match(worker, /"\.\/role-gate\.css"/);
  assert.match(worker, /"\.\/role-gate\.png"/);
});


test("role selection and login use a dark opaque Marketplace backdrop", () => {
  const roleCss = fs.readFileSync("vkus/assets/marketplace_web/role-gate.css", "utf8");
  const stylesCss = fs.readFileSync("vkus/assets/marketplace_web/styles.css", "utf8");
  assert.match(roleCss, /\.gate-backdrop\s*\{[^}]*background:rgba\(1,4,14,\.94\)/s);
  assert.match(roleCss, /\.gate-backdrop\s*\{[^}]*backdrop-filter:blur\(14px\)/s);
  assert.match(stylesCss, /\.gate-backdrop,\.modal-backdrop\s*\{[^}]*background:rgba\(1,4,14,\.94\)/s);
  assert.match(stylesCss, /\.gate-backdrop,\.modal-backdrop\s*\{[^}]*backdrop-filter:blur\(14px\)/s);
});

test("PWA provides a PNG home-screen icon for iOS Safari", () => {
  const html = fs.readFileSync("vkus/assets/marketplace_web/index.html", "utf8");
  const manifest = fs.readFileSync("vkus/assets/marketplace_web/manifest.webmanifest", "utf8");
  const icon = fs.statSync("vkus/assets/marketplace_web/icons/apple-touch-icon.png");
  assert.match(html, /<link rel="apple-touch-icon" href="icons\/apple-touch-icon\.png">/);
  assert.equal((html.match(/rel="apple-touch-icon"/g) || []).length, 1);
  assert.match(manifest, /icons\/apple-touch-icon\.png/);
  assert.ok(icon.size > 1000, "The PNG home-screen icon should be present");
});


test("Marketplace listing cards show both region and city when available", () => {
  const app = fs.readFileSync("vkus/assets/marketplace_web/app.js", "utf8");
  assert.match(app, /card-city[^\n]*item\.region/);
  assert.match(app, /item\.city/);
});


test("Marketplace sort supports newest, oldest and priced-first without comparing currencies", () => {
  const appSource = fs.readFileSync("vkus/assets/marketplace_web/app.js", "utf8");
  const elements = new Map();
  const element = () => ({
    onclick: null, value: "", textContent: "", innerHTML: "",
    dataset: {}, classList: { add() {}, remove() {}, toggle() {} },
    addEventListener() {}, querySelectorAll() { return []; }
  });
  const document = {
    readyState: "loading",
    getElementById(id) { if (!elements.has(id)) elements.set(id, element()); return elements.get(id); },
    querySelectorAll() { return []; }
  };
  const window = { addEventListener() {}, setTimeout() {} };
  vm.runInNewContext(appSource, { window, document, console, Intl, Date, Math, JSON, Number, String, Array, Object });
  assert.equal(typeof window.vkusSortListings, "function");
  const rows = [
    { id: "new", created_at: "2026-12-06T10:00:00Z", price: 500, currency: "RUB" },
    { id: "cheap", created_at: "2026-12-05T10:00:00Z", price: 100, currency: "EUR" },
    { id: "free", created_at: "2026-12-04T10:00:00Z", price: null, currency: "RUB" },
    { id: "old", created_at: "2026-12-03T10:00:00Z", price: 900, currency: "USD" }
  ];
  assert.deepEqual(Array.from(window.vkusSortListings(rows, "newest"), row => row.id), ["new", "cheap", "free", "old"]);
  assert.deepEqual(Array.from(window.vkusSortListings(rows, "oldest"), row => row.id), ["old", "free", "cheap", "new"]);
  assert.deepEqual(Array.from(window.vkusSortListings(rows, "priced"), row => row.id), ["new", "cheap", "old", "free"]);
});
