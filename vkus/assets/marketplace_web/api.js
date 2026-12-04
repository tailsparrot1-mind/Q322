/* Vkus Marketplace transport adapter.
 * Desktop keeps its Python/WebView RPC. Web/PWA uses the same Supabase project
 * directly with the public publishable key; RLS remains the security boundary.
 */
(() => {
  "use strict";
  const SUPABASE_URL = "https://tynutsraotlptyznbpfc.supabase.co";
  const SUPABASE_KEY = "sb_publishable_srOxC-k9uOqtl51SWYz8dg_AZ7Pd6Do";
  const SESSION_KEY = "vkus.marketplace.auth.v1";
  const API_BASE = SUPABASE_URL.replace(/\/$/, "");
  let session = null;

  function readSession() {
    try {
      const value = JSON.parse(localStorage.getItem(SESSION_KEY) || "null");
      if (value && value.access_token && value.refresh_token) session = value;
    } catch (_) { session = null; }
  }
  function saveSession(value) {
    session = value && value.access_token ? value : null;
    try {
      if (session) localStorage.setItem(SESSION_KEY, JSON.stringify(session));
      else localStorage.removeItem(SESSION_KEY);
    } catch (_) { /* Private browsing may disable persistent storage. */ }
  }
  function user() { return session && session.user ? session.user : {}; }
  function role() { return (user().user_metadata || {}).marketplace_role || ""; }
  function authHeaders() {
    return session ? { Authorization: "Bearer " + session.access_token } : {};
  }
  async function request(path, options = {}, authenticated = false) {
    if (authenticated) await ensureFreshSession();
    const headers = {
      apikey: SUPABASE_KEY,
      Accept: "application/json",
      ...(options.body ? { "Content-Type": "application/json" } : {}),
      ...(authenticated ? authHeaders() : { Authorization: "Bearer " + SUPABASE_KEY }),
      ...(options.headers || {})
    };
    let response;
    try {
      response = await fetch(API_BASE + path, { ...options, headers });
    } catch (_) {
      throw new Error("Нет соединения с Marketplace. Проверьте интернет.");
    }
    const raw = await response.text();
    let data = null;
    try { data = raw ? JSON.parse(raw) : null; } catch (_) {}
    if (!response.ok) {
      const message = data && (data.msg || data.message || data.error_description || data.error);
      if (response.status === 429) throw new Error("Слишком много запросов. Повторите позже.");
      const error = new Error(message || ("Ошибка Marketplace (HTTP " + response.status + ")."));
      error.status = response.status;
      throw error;
    }
    return data;
  }
  function jsonBody(value) { return JSON.stringify(value); }
  async function ensureFreshSession() {
    if (!session) throw new Error("Для этого действия войдите в аккаунт Vkus.");
    if (session.expires_at && session.expires_at > Math.floor(Date.now() / 1000) + 60) return;
    let refreshed;
    try {
      refreshed = await request("/auth/v1/token?grant_type=refresh_token", {
        method: "POST", body: jsonBody({ refresh_token: session.refresh_token })
      });
    } catch (error) {
      if ([400, 401, 403].includes(error.status)) saveSession(null);
      throw error;
    }
    if (!refreshed || !refreshed.access_token || !refreshed.refresh_token) {
      saveSession(null);
      throw new Error("Сессия истекла. Войдите снова.");
    }
    saveSession({ ...refreshed, expires_at: refreshed.expires_at || Math.floor(Date.now() / 1000) + (refreshed.expires_in || 3600) });
  }
  async function authRequest(path, payload) {
    return request(path, { method: "POST", body: jsonBody(payload) });
  }
  function profileState(rows) { return rows && rows[0] ? rows[0] : {}; }
  const categories = ["Товары", "Услуги", "Работа", "Подряд и задачи", "Аренда", "Покупка", "Продажа", "Другое"];
  const publicSelect = "id,owner_id,kind,category,title,description,region,district,city,price,currency,contact,status,created_at,updated_at";
  async function searchListings(args = {}) {
    const params = new URLSearchParams({
      select: publicSelect, status: "eq.Активно", order: "created_at.desc", limit: "100", offset: "0"
    });
    const kind = ["Ищу", "Предлагаю"].includes(args.kind) ? args.kind : "Все типы";
    const category = categories.includes(args.category) ? args.category : "Все категории";
    if (kind !== "Все типы") params.set("kind", "eq." + kind);
    if (category !== "Все категории") params.set("category", "eq." + category);
    const region = String(args.region || "").trim().slice(0, 80);
    if (region) params.set("region", "ilike.*" + region.replace(/[,*()]/g, "") + "*");
    const city = String(args.city || "").trim().slice(0, 80);
    if (city) params.set("city", "ilike.*" + city.replace(/[,*()]/g, "") + "*");
    const search = String(args.search || "").trim().slice(0, 160).replace(/[%_*(),]/g, " ");
    if (search) params.set("or", "(title.ilike.*" + search + "*,description.ilike.*" + search + "*,city.ilike.*" + search + "*,region.ilike.*" + search + "*,category.ilike.*" + search + "*)");
    return (await request("/rest/v1/marketplace_listings?" + params, {}, !!session)) || [];
  }
  function publicRows(rows) { return (rows || []).map(row => Object.fromEntries(Object.entries(row).filter(([key]) => publicSelect.split(",").includes(key)))); }
  function statePayload(rows, error = "") {
    return {
      authenticated: !!(session && session.access_token),
      role: role(), email: user().email || "", user_id: user().id || "",
      session_persistent: !!session, listings: publicRows(rows), error,
      connection_label: "Общая база Vkus · HTTPS", categories
    };
  }
  async function setRole(value) {
    if (!["Соискатель", "Рекламодатель"].includes(value)) throw new Error("Выберите роль перед регистрацией.");
    const updated = await request("/auth/v1/user", {
      method: "PUT", body: jsonBody({ data: { ...(user().user_metadata || {}), marketplace_role: value } })
    }, true);
    if (updated) saveSession({ ...session, user: updated });
    return value;
  }
  function normalizeListing(payload = {}) {
    const required = ["kind", "category", "title", "description", "city"];
    if (required.some(key => !String(payload[key] || "").trim())) throw new Error("Заполните тип, категорию, заголовок, описание и город.");
    if (!["Ищу", "Предлагаю"].includes(payload.kind)) throw new Error("Неизвестный тип объявления.");
    if (!categories.includes(payload.category)) throw new Error("Неизвестная категория.");
    const title = String(payload.title).trim(), description = String(payload.description).trim(), city = String(payload.city).trim();
    if (title.length > 120 || description.length > 5000 || city.length > 80) throw new Error("Превышена допустимая длина заголовка, описания или города.");
    let price = payload.price;
    if (price !== "" && price !== null && price !== undefined) {
      price = Number(String(price).replace(",", "."));
      if (!Number.isFinite(price) || price < 0) throw new Error("Цена или бюджет должны быть неотрицательным числом.");
    } else price = null;
    const region = String(payload.region || "").trim().slice(0, 80);
    const currency = payload.currency || "RUB";
    if (!["RUB", "EUR", "USD"].includes(currency)) throw new Error("Выберите поддерживаемую валюту.");
    return { kind: payload.kind, category: payload.category, title, description, region, city, price, currency, contact: String(payload.contact || "").trim() };
  }
  async function invokeDirect(name, data = {}) {
    switch (name) {
      case "marketplace_bootstrap": {
        const hadSession = !!session;
        try {
          return statePayload(await searchListings());
        } catch (error) {
          // A revoked/expired saved session must not block public guest browsing.
          if (!hadSession || ![400, 401, 403].includes(error.status)) throw error;
          saveSession(null);
          return statePayload(await searchListings());
        }
      }
      case "marketplace_search":
        return { listings: publicRows(await searchListings(data)), error: "" };
      case "marketplace_sign_up": {
        const roleValue = data.role;
        if (!["Соискатель", "Рекламодатель"].includes(roleValue)) throw new Error("Выберите роль перед регистрацией.");
        if (String(data.password || "").length < 8) throw new Error("Пароль должен содержать не менее 8 символов.");
        const result = await authRequest("/auth/v1/signup", { email: String(data.email || "").trim(), password: data.password, data: { marketplace_role: roleValue } });
        if (result && result.access_token) saveSession({ ...result, expires_at: result.expires_at || Math.floor(Date.now() / 1000) + (result.expires_in || 3600) });
        return { ok: true, authenticated: !!session, role: roleValue, email: user().email || "", message: session ? "Регистрация завершена." : "Аккаунт создан. Подтвердите email по ссылке из письма, затем войдите." };
      }
      case "marketplace_sign_in": {
        const result = await authRequest("/auth/v1/token?grant_type=password", { email: String(data.email || "").trim(), password: data.password });
        if (!result || !result.access_token) throw new Error("Не удалось войти. Проверьте email и пароль.");
        saveSession({ ...result, expires_at: result.expires_at || Math.floor(Date.now() / 1000) + (result.expires_in || 3600) });
        const savedRole = role();
        if (savedRole && savedRole !== data.role) return { ok: false, message: "У аккаунта уже сохранена роль: " + savedRole + ". Выберите соответствующую карточку." };
        if (!savedRole) await setRole(data.role);
        return { ok: true, authenticated: true, role: role(), email: user().email || "" };
      }
      case "marketplace_sign_out":
        try { if (session) await request("/auth/v1/logout", { method: "POST" }, true); }
        finally { saveSession(null); }
        return { ok: true };
      case "marketplace_create_listing": {
        const payload = { ...normalizeListing(data.payload), owner_id: user().id };
        const rows = await request("/rest/v1/marketplace_listings", { method: "POST", body: jsonBody(payload), headers: { Prefer: "return=representation" } }, true);
        return { ok: true, listing: publicRows(rows)[0] };
      }
      case "marketplace_update_listing": {
        const rows = await request("/rest/v1/marketplace_listings?id=eq." + encodeURIComponent(data.listing_id), { method: "PATCH", body: jsonBody(normalizeListing(data.payload)), headers: { Prefer: "return=representation" } }, true);
        if (!rows || !rows.length) throw new Error("Объявление не найдено или нет прав на изменение.");
        return { ok: true, listing: publicRows(rows)[0] };
      }
      case "marketplace_delete_listing":
        await request("/rest/v1/marketplace_listings?id=eq." + encodeURIComponent(data.listing_id), { method: "DELETE" }, true);
        return { ok: true };
      case "marketplace_respond": {
        const message = String(data.message || "").trim();
        if (!message || message.length > 2000) throw new Error("Сообщение должно содержать от 1 до 2000 символов.");
        await request("/rest/v1/marketplace_responses", { method: "POST", body: jsonBody({ listing_id: String(data.listing_id), sender_id: user().id, message }), headers: { Prefer: "return=minimal" } }, true);
        return { ok: true };
      }
      case "marketplace_get_profile": {
        const rows = await request("/rest/v1/marketplace_profiles?select=id,display_name,city,avatar_url&id=eq." + encodeURIComponent(user().id) + "&limit=1", {}, true);
        return { ok: true, profile: profileState(rows) };
      }
      case "marketplace_save_profile": {
        const display_name = String(data.display_name || "").trim(), city = String(data.city || "").trim();
        if (!display_name || display_name.length > 80 || city.length > 80) throw new Error("Проверьте имя профиля и город (до 80 символов).");
        const rows = await request("/rest/v1/marketplace_profiles?on_conflict=id", { method: "POST", body: jsonBody({ id: user().id, display_name, city: city || null }), headers: { Prefer: "resolution=merge-duplicates,return=representation" } }, true);
        return { ok: true, profile: profileState(rows) };
      }
      case "marketplace_inbox": {
        const select = "id,listing_id,sender_id,message,status,created_at,listing:marketplace_listings!inner(id,title,owner_id)";
        const params = new URLSearchParams({ select, "listing.owner_id": "eq." + user().id, order: "created_at.desc", limit: "100" });
        const rows = await request("/rest/v1/marketplace_responses?" + params, {}, true);
        return { ok: true, responses: (rows || []).map(row => ({ id: row.id, listing_id: row.listing_id, listing_title: (row.listing || {}).title || "", sender_id: row.sender_id, message: row.message || "", status: row.status || "Новый", created_at: row.created_at || "" })) };
      }
      case "marketplace_update_response": {
        if (!["Просмотрен", "Принят", "Отклонён"].includes(data.status)) throw new Error("Недопустимый статус отклика.");
        const rows = await request("/rest/v1/marketplace_responses?id=eq." + encodeURIComponent(data.response_id), { method: "PATCH", body: jsonBody({ status: data.status }), headers: { Prefer: "return=representation" } }, true);
        if (!rows || !rows.length) throw new Error("Отклик не найден или нет прав на изменение.");
        return { ok: true, response: rows[0] };
      }
      default: throw new Error("Неизвестная операция Marketplace: " + name);
    }
  }
  readSession();
  window.marketplaceInvoke = async (name, data = {}) => {
    if (window.tkwry && typeof window.tkwry.invoke === "function") return window.tkwry.invoke(name, data);
    try { return await invokeDirect(name, data); }
    catch (error) {
      if (name === "marketplace_search") return { listings: [], error: error.message || "Ошибка поиска" };
      if (name === "marketplace_bootstrap") return statePayload([], error.message || "Ошибка загрузки Marketplace");
      return { ok: false, message: error.message || "Ошибка Marketplace" };
    }
  };
})();
