import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { test } from "node:test";

import { parseArgs } from "../src/args.mjs";
import { Client, ApiError } from "../src/client.mjs";
import { configPath, loadConfig, saveConfig, clearAuth } from "../src/config.mjs";
import { buildScheduleInput, describeSchedule, normalizeTime, parseDuration, parseWeekly } from "../src/schedule.mjs";

test("parseArgs handles flags, equals, booleans and positionals", () => {
  const { positionals, flags } = parseArgs([
    "task",
    "create",
    "--name",
    "早报",
    "--prompt=总结今天新闻",
    "--every",
    "30m",
    "--disabled",
    "extra",
  ]);
  assert.deepEqual(positionals, ["task", "create", "extra"]);
  assert.equal(flags.name, "早报");
  assert.equal(flags.prompt, "总结今天新闻");
  assert.equal(flags.every, "30m");
  assert.equal(flags.disabled, true);
});

test("schedule helpers validate and build inputs", () => {
  assert.equal(parseDuration("30m"), 30);
  assert.equal(parseDuration("2h"), 120);
  assert.equal(parseDuration("1d"), 1440);
  assert.throws(() => parseDuration("1m"));
  assert.equal(normalizeTime("9:05"), "09:05");
  assert.throws(() => normalizeTime("25:00"));
  assert.deepEqual(parseWeekly("1,3,5@09:00"), { weekdays: [1, 3, 5], time_of_day: "09:00" });
  assert.deepEqual(parseWeekly("mon,wed"), { weekdays: [1, 3], time_of_day: "09:00" });
  assert.throws(() => parseWeekly("foo@09:00"));
  assert.deepEqual(buildScheduleInput({ every: "45m" }), { schedule_kind: "interval", interval_minutes: 45 });
  assert.deepEqual(buildScheduleInput({ daily: "9:00" }), { schedule_kind: "daily", time_of_day: "09:00" });
  assert.deepEqual(buildScheduleInput({ weekly: "sun@10:30" }), {
    schedule_kind: "weekly",
    weekdays: [7],
    time_of_day: "10:30",
  });
  assert.deepEqual(buildScheduleInput({ cron: "0 9 * * 1-5" }), { schedule_kind: "cron", cron_expr: "0 9 * * 1-5" });
  assert.throws(() => buildScheduleInput({}));
  assert.equal(describeSchedule({ schedule_kind: "interval", interval_minutes: 120 }), "每 2 小时");
  assert.equal(describeSchedule({ schedule_kind: "daily", time_of_day: "09:30" }), "每天 09:30");
  assert.equal(
    describeSchedule({ schedule_kind: "weekly", weekdays: [1, 3], time_of_day: "09:00" }),
    "每周一、周三 09:00",
  );
  assert.equal(describeSchedule({ schedule_kind: "cron", cron_expr: "*/15 * * * *" }), "Cron：*/15 * * * *");
});

test("config load/save/clear with custom path", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "allroad-cli-"));
  const file = path.join(dir, "config.json");
  const prev = process.env.ALLROAD_CONFIG;
  process.env.ALLROAD_CONFIG = file;
  try {
    assert.equal(configPath(), file);
    const cfg = loadConfig();
    assert.equal(cfg.accessToken, null);
    cfg.baseUrl = "https://example.com";
    cfg.accessToken = "a";
    cfg.refreshToken = "r";
    cfg.user = { username: "allroad" };
    saveConfig(cfg);
    const loaded = loadConfig();
    assert.equal(loaded.baseUrl, "https://example.com");
    assert.equal(loaded.accessToken, "a");
    if (process.platform !== "win32") {
      assert.equal(fs.statSync(file).mode & 0o777, 0o600);
    }
    clearAuth(loaded);
    assert.equal(loaded.accessToken, null);
    assert.equal(loadConfig().refreshToken, null);
  } finally {
    if (prev === undefined) delete process.env.ALLROAD_CONFIG;
    else process.env.ALLROAD_CONFIG = prev;
  }
});

test("client maps errors, refreshes token on 401 and builds ws url", async () => {
  const calls = [];
  const responses = [
    () => new Response(JSON.stringify({ code: "AUTH_TOKEN_EXPIRED", message: "登录已过期" }), { status: 401 }),
    () => new Response(JSON.stringify({ access_token: "new-access", refresh_token: "new-refresh" }), { status: 200 }),
    () => new Response(JSON.stringify([{ id: "1" }]), { status: 200 }),
  ];
  const fetchImpl = async (url, opts) => {
    calls.push({ url, method: opts.method, auth: opts.headers?.Authorization });
    return responses.shift()();
  };
  const saved = [];
  const client = new Client({
    baseUrl: "https://121.40.40.75/",
    accessToken: "old-access",
    refreshToken: "old-refresh",
    fetchImpl,
    onTokens: (t) => saved.push(t),
  });
  const data = await client.request("GET", "/v1/agents");
  assert.deepEqual(data, [{ id: "1" }]);
  assert.equal(calls.length, 3);
  assert.equal(calls[0].auth, "Bearer old-access");
  assert.equal(calls[1].url, "https://121.40.40.75/v1/auth/refresh");
  assert.equal(calls[2].auth, "Bearer new-access");
  assert.deepEqual(saved.at(-1), { accessToken: "new-access", refreshToken: "new-refresh" });
  assert.equal(client.wsUrl("/v1/stream"), "wss://121.40.40.75/v1/stream");
  assert.equal(new Client({ baseUrl: "http://127.0.0.1:8000" }).wsUrl("/x"), "ws://127.0.0.1:8000/x");

  const failing = new Client({
    baseUrl: "http://x",
    fetchImpl: async () => new Response(JSON.stringify({ code: "RESOURCE_NOT_FOUND", message: "不存在" }), { status: 404 }),
  });
  await assert.rejects(() => failing.request("GET", "/v1/x"), (err) => {
    assert.ok(err instanceof ApiError);
    assert.equal(err.code, "RESOURCE_NOT_FOUND");
    assert.equal(err.status, 404);
    return true;
  });

  const offline = new Client({
    baseUrl: "http://x",
    fetchImpl: async () => {
      throw new TypeError("fetch failed");
    },
  });
  await assert.rejects(() => offline.request("GET", "/v1/x"), (err) => err.code === "NETWORK_ERROR");
});
