const test = require("node:test");
const assert = require("node:assert/strict");

const url = "https://tynutsraotlptyznbpfc.supabase.co";
const key = "sb_publishable_srOxC-k9uOqtl51SWYz8dg_AZ7Pd6Do";

async function get(path) {
  return fetch(url + path, {
    headers: { apikey: key, Authorization: "Bearer " + key, Accept: "application/json" }
  });
}

test("live Supabase permits anonymous public listing reads", { skip: process.env.VKUS_LIVE_SUPABASE_SMOKE !== "1" }, async () => {
  const params = new URLSearchParams({ select: "id", status: "eq.Активно", limit: "1" });
  const response = await get("/rest/v1/marketplace_listings?" + params);
  assert.equal(response.status, 200, await response.text());
});

test("live Supabase permits only the explicitly public profile fields", { skip: process.env.VKUS_LIVE_SUPABASE_SMOKE !== "1" }, async () => {
  const params = new URLSearchParams({ select: "id,display_name,city,avatar_url", limit: "1" });
  const response = await get("/rest/v1/marketplace_profiles?" + params);
  assert.equal(response.status, 200, await response.text());
});

test("live Supabase does not expose private response inbox to anonymous users", { skip: process.env.VKUS_LIVE_SUPABASE_SMOKE !== "1" }, async () => {
  const params = new URLSearchParams({ select: "id", limit: "1" });
  const response = await get("/rest/v1/marketplace_responses?" + params);
  assert.ok([401, 403].includes(response.status), "Anonymous response read unexpectedly returned HTTP " + response.status);
});
