import test from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import worker from "../dist/index.js";

const plan = {
  id: "basic",
  title: "Базовый",
  description: "Test plan",
  amount_minor: 7990000,
  currency: "RUB",
  duration_days: 365,
  is_active: 1,
};

function makeEnv({ emailAllowed = true, ipAllowed = true, paymentsConfigured = true } = {}) {
  const calls = [];
  const statusToken = "a".repeat(64);
  const statusTokenHash = createHash("sha256").update(statusToken).digest("hex");
  const db = {
    prepare(sql) {
      const statement = {
        values: [],
        bind(...values) { this.values = values; return this; },
        async first() {
          calls.push({ type: "first", sql, values: this.values });
          if (sql.includes("FROM plans WHERE id=?")) return plan;
          if (sql.includes("status_token_hash") && this.values[1] === statusTokenHash) {
            return { id: this.values[0], status: "paid", created_at: "2026-12-04 10:00:00", paid_at: "2026-12-04 10:01:00", delivery_status: "sent" };
          }
          return null;
        },
        async run() {
          calls.push({ type: "run", sql, values: this.values });
          return { meta: { changes: 1 } };
        },
        async all() { return { results: [] }; },
      };
      return statement;
    },
    async batch() { throw new Error("Unexpected batch call"); },
  };
  const limiter = (allowed, name) => ({
    async limit({ key }) {
      calls.push({ type: "limit", name, key });
      return { success: allowed };
    },
  });
  return {
    calls,
    env: {
      DB: db,
      ASSETS: { fetch: async (request) => new Response("asset:" + new URL(request.url).pathname) },
      PUBLIC_BASE_URL: paymentsConfigured ? "https://vkus-license-store.workers.dev" : "https://REPLACE_WITH_WORKERS_DEV_HOST",
      ROBOKASSA_URL: "https://auth.robokassa.ru/Merchant/Index.aspx",
      ROBOKASSA_HASH_ALGORITHM: "SHA-256",
      CURRENCY: "RUB",
      ...(paymentsConfigured ? {
        ROBOKASSA_MERCHANT_LOGIN: "merchant",
        ROBOKASSA_PASSWORD_1: "password1",
      } : {}),
      ORDER_EMAIL_RATE_LIMITER: limiter(emailAllowed, "email"),
      ORDER_IP_RATE_LIMITER: limiter(ipAllowed, "ip"),
    },
  };
}

function orderRequest(email = "buyer@example.com") {
  return new Request("https://vkus-license-store.workers.dev/api/orders", {
    method: "POST",
    headers: { "content-type": "application/json", "CF-Connecting-IP": "203.0.113.10" },
    body: JSON.stringify({ plan_id: "basic", email }),
  });
}

test("checkout rate limits by normalized email before database access", async () => {
  const { env, calls } = makeEnv({ emailAllowed: false });
  const response = await worker.fetch(orderRequest(" Buyer@Example.com "), env);
  assert.equal(response.status, 429);
  assert.deepEqual(await response.json(), { error: "rate_limited" });
  assert.equal(response.headers.get("retry-after"), "60");
  assert.deepEqual(calls, [{ type: "limit", name: "email", key: "buyer@example.com" }]);
});

test("checkout applies the IP guard after the email guard", async () => {
  const { env, calls } = makeEnv({ ipAllowed: false });
  const response = await worker.fetch(orderRequest(), env);
  assert.equal(response.status, 429);
  assert.deepEqual(calls, [
    { type: "limit", name: "email", key: "buyer@example.com" },
    { type: "limit", name: "ip", key: "203.0.113.10" },
  ]);
});

test("valid checkout creates a pending order and a signed sandbox payment URL", async () => {
  const { env, calls } = makeEnv();
  const response = await worker.fetch(orderRequest(), env);
  assert.equal(response.status, 201);
  const payload = await response.json();
  assert.equal(payload.status, "pending");
  assert.match(payload.order_id, /^[0-9a-f-]{36}$/i);
  assert.match(payload.status_token, /^[a-f0-9]{64}$/i);

  const paymentUrl = new URL(payload.payment_url);
  assert.equal(paymentUrl.origin, "https://auth.robokassa.ru");
  assert.equal(paymentUrl.searchParams.get("IsTest"), "1");
  assert.equal(paymentUrl.searchParams.get("MerchantLogin"), "merchant");
  assert.equal(paymentUrl.searchParams.get("Shp_order"), payload.order_id);
  assert.ok(paymentUrl.searchParams.get("SignatureValue"));
  assert.equal(calls.filter(call => call.type === "run").length, 1);
  assert.equal(calls.find(call => call.type === "run").values[0], payload.order_id);
  const savedTokenHash = calls.find(call => call.type === "run").values[6];
  assert.equal(savedTokenHash, createHash("sha256").update(payload.status_token).digest("hex"));
  assert.notEqual(savedTokenHash, payload.status_token);
});

test("invalid email is rejected before rate-limit or database calls", async () => {
  const { env, calls } = makeEnv();
  const response = await worker.fetch(orderRequest("not-an-email"), env);
  assert.equal(response.status, 400);
  assert.deepEqual(await response.json(), { error: "invalid_email" });
  assert.deepEqual(calls, []);
});


test("CORS allows only the configured storefront origin", async () => {
  const { env } = makeEnv();
  const allowed = await worker.fetch(new Request("https://vkus-license-store.workers.dev/api/health", {
    method: "OPTIONS",
    headers: { Origin: "https://vkus-license-store.workers.dev" },
  }), env);
  assert.equal(allowed.status, 204);
  assert.equal(allowed.headers.get("access-control-allow-origin"), "https://vkus-license-store.workers.dev");

  const denied = await worker.fetch(new Request("https://vkus-license-store.workers.dev/api/health", {
    method: "OPTIONS",
    headers: { Origin: "https://unrelated-project.workers.dev" },
  }), env);
  assert.equal(denied.status, 204);
  assert.equal(denied.headers.get("access-control-allow-origin"), null);
});

test("Robokassa callback with an invalid signature is rejected before database access", async () => {
  const { env, calls } = makeEnv();
  env.ROBOKASSA_PASSWORD_2 = "password2";
  env.LICENSE_ENCRYPTION_KEY = Buffer.alloc(32, 7).toString("base64");
  const body = new URLSearchParams({
    OutSum: "79900.00",
    InvId: "12345",
    SignatureValue: "invalid",
    Shp_order: "00000000-0000-4000-8000-000000000000",
  });
  const response = await worker.fetch(new Request("https://vkus-license-store.workers.dev/robokassa/result", {
    method: "POST",
    headers: { "content-type": "application/x-www-form-urlencoded" },
    body,
  }), env);
  assert.equal(response.status, 403);
  assert.equal(await response.text(), "BAD_SIGNATURE");
  assert.deepEqual(calls, []);
});

test("license activation rejects malformed keys before database access", async () => {
  const { env, calls } = makeEnv();
  const response = await worker.fetch(new Request("https://vkus-license-store.workers.dev/api/licenses/activate", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ license_key: "not-a-license", installation_id: "installation-123" }),
  }), env);
  assert.equal(response.status, 400);
  assert.deepEqual(await response.json(), { error: "invalid_credentials" });
  assert.deepEqual(calls, []);
});


test("order status requires the opaque bearer token and reveals no personal data", async () => {
  const { env } = makeEnv();
  const orderId = "00000000-0000-4000-8000-000000000000";
  const response = await worker.fetch(new Request("https://vkus-license-store.workers.dev/api/orders/" + orderId, {
    headers: { Authorization: "Bearer " + "a".repeat(64) },
  }), env);
  assert.equal(response.status, 200);
  const payload = await response.json();
  assert.deepEqual(payload, {
    order_id: orderId,
    status: "paid",
    created_at: "2026-12-04 10:00:00",
    paid_at: "2026-12-04 10:01:00",
    license_delivery_status: "sent",
  });
  assert.equal("email" in payload, false);
  assert.equal("license_key" in payload, false);
});

test("order status hides orders when the bearer token is missing or incorrect", async () => {
  const { env, calls } = makeEnv();
  const orderId = "00000000-0000-4000-8000-000000000000";
  const missing = await worker.fetch(new Request("https://vkus-license-store.workers.dev/api/orders/" + orderId), env);
  assert.equal(missing.status, 404);
  assert.deepEqual(await missing.json(), { error: "not_found" });
  assert.equal(calls.length, 0);

  const wrong = await worker.fetch(new Request("https://vkus-license-store.workers.dev/api/orders/" + orderId, {
    headers: { Authorization: "Bearer " + "b".repeat(64) },
  }), env);
  assert.equal(wrong.status, 404);
  assert.deepEqual(await wrong.json(), { error: "not_found" });
});

test("Robokassa return routes serve the dedicated success and failure pages", async () => {
  const { env } = makeEnv();
  const success = await worker.fetch(new Request("https://vkus-license-store.workers.dev/robokassa/success"), env);
  const failure = await worker.fetch(new Request("https://vkus-license-store.workers.dev/robokassa/fail"), env);
  assert.equal(await success.text(), "asset:/success.html");
  assert.equal(await failure.text(), "asset:/fail.html");
});
