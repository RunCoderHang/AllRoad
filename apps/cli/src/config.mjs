import fs from "node:fs";
import os from "node:os";
import path from "node:path";

export function configPath() {
  if (process.env.ALLROAD_CONFIG) return process.env.ALLROAD_CONFIG;
  return path.join(os.homedir(), ".allroad", "config.json");
}

const DEFAULT_CONFIG = {
  baseUrl: "http://127.0.0.1:8000",
  accessToken: null,
  refreshToken: null,
  user: null,
  currentAgentId: null,
  currentConversationId: null,
};

export function loadConfig() {
  let raw = {};
  try {
    raw = JSON.parse(fs.readFileSync(configPath(), "utf8"));
  } catch {
    raw = {};
  }
  return {
    ...DEFAULT_CONFIG,
    ...(raw && typeof raw === "object" ? raw : {}),
  };
}

export function saveConfig(config) {
  const file = configPath();
  fs.mkdirSync(path.dirname(file), { recursive: true, mode: 0o700 });
  fs.writeFileSync(file, `${JSON.stringify(config, null, 2)}\n`, { mode: 0o600 });
  try {
    fs.chmodSync(file, 0o600);
  } catch {
    // 忽略不支持 chmod 的平台
  }
}

export function clearAuth(config) {
  config.accessToken = null;
  config.refreshToken = null;
  config.user = null;
  saveConfig(config);
  return config;
}
