#!/usr/bin/env node
import { readFileSync } from "node:fs";
import { parseArgs } from "../src/args.mjs";
import { loadConfig, saveConfig } from "../src/config.mjs";
import { ApiError, Client } from "../src/client.mjs";
import {
  cmdAgents,
  cmdChat,
  cmdLogin,
  cmdLogout,
  cmdSkills,
  cmdStatus,
  cmdSync,
  cmdTasks,
  printHelp,
} from "../src/commands.mjs";

const pkg = JSON.parse(readFileSync(new URL("../package.json", import.meta.url), "utf8"));
const { positionals, flags } = parseArgs(process.argv.slice(2));

if (flags.version || flags.v) {
  console.log(pkg.version);
  process.exit(0);
}
if (positionals.length === 0 || flags.help || flags.h) {
  printHelp();
  process.exit(0);
}

const [command, ...rest] = positionals;
const config = loadConfig();
if (flags.url) config.baseUrl = String(flags.url).replace(/\/+$/, "");

const client = new Client({
  baseUrl: config.baseUrl,
  accessToken: config.accessToken,
  refreshToken: config.refreshToken,
  onTokens: (tokens) => {
    config.accessToken = tokens.accessToken;
    config.refreshToken = tokens.refreshToken;
    saveConfig(config);
  },
});

const ctx = {
  client,
  config,
  positionals: rest,
  flags,
  json: Boolean(flags.json),
  saveConfig: () => saveConfig(config),
};

const COMMANDS = {
  login: cmdLogin,
  logout: cmdLogout,
  status: cmdStatus,
  whoami: cmdStatus,
  agents: cmdAgents,
  agent: cmdAgents,
  skills: cmdSkills,
  skill: cmdSkills,
  task: cmdTasks,
  tasks: cmdTasks,
  sync: cmdSync,
  chat: cmdChat,
};

try {
  const handler = COMMANDS[command];
  if (!handler) {
    console.error(`未知命令：${command}\n运行 allroad --help 查看可用命令`);
    process.exit(1);
  }
  await handler(ctx);
} catch (err) {
  if (err instanceof ApiError) {
    console.error(`错误 [${err.code}]：${err.message}`);
    if (err.code === "TOTP_REQUIRED") console.error("请追加 --totp <6位动态码> 重新登录");
  } else {
    console.error(`错误：${err?.message || err}`);
  }
  process.exit(1);
}
