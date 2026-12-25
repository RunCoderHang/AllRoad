import readline from "node:readline";
import { Writable } from "node:stream";
import os from "node:os";
import { configPath, clearAuth } from "./config.mjs";
import { Client } from "./client.mjs";
import { buildScheduleInput, describeSchedule, normalizeTime } from "./schedule.mjs";
import { fmtTask, fmtTime, truncate, statusLabel } from "./format.mjs";

export function printHelp() {
  console.log(`AllRoad CLI — 单人自托管多智能体助手命令行客户端

用法：allroad <命令> [子命令] [选项]

认证与状态
  login --url <地址> --username <用户名> --password <密码> [--totp <动态码>]
  logout                         退出登录并吊销当前设备
  status                         查看登录状态、当前智能体与当前会话

智能体与技能
  agents                         列出智能体（当前使用的带 * 标记）
  agents use <名称|ID>           切换当前智能体（chat 默认使用）
  agents create --name <名称> --prompt <系统提示词> [--description <简介>] [--tools calc,kb_retrieve]
  agents delete <名称|ID>
  skills                         列出技能

定时任务
  task                           列出定时任务
  task create --name <名称> --prompt <提示词> [--agent <名称|ID>]
              (--every 30m | --daily 09:00 | --weekly 1,3,5@09:00 | --cron "0 9 * * *")
              [--tz Asia/Shanghai] [--disabled]
  task run <ID前缀|名称> [--wait] 立即运行一次（--wait 等待结果并打印摘要）
  task runs <ID前缀|名称>        查看运行历史
  task enable|disable <ID前缀|名称>
  task delete <ID前缀|名称>

同步与会话
  sync status                    查看同步状态与最近会话
  sync pull [--limit 15]         拉取最近会话列表（按日期分组）
  chat [--agent <名称|ID>] [--conversation <ID>] [--message <单次消息>]
                                 进入流式对话 REPL（支持 /exit /new /agent /skills /task /sync /history）

全局选项
  --url <地址>                   临时覆盖服务器地址（默认取配置文件）
  --json                         列表类命令输出原始 JSON
  --help / --version

配置文件：${configPath()}（也可用环境变量 ALLROAD_CONFIG 指定路径）
环境变量：ALLROAD_URL / ALLROAD_USER / ALLROAD_PASSWORD`);
}

function askHidden(promptText) {
  return new Promise((resolve) => {
    let muted = false;
    const out = new Writable({
      write(chunk, enc, cb) {
        if (!muted) process.stdout.write(chunk, enc);
        cb();
      },
    });
    const rl = readline.createInterface({ input: process.stdin, output: out, terminal: true });
    process.stdout.write(promptText);
    muted = true;
    rl.question("", (answer) => {
      muted = false;
      rl.close();
      process.stdout.write("\n");
      resolve(answer);
    });
  });
}

function deviceName() {
  return `CLI · ${os.hostname() || "terminal"}`;
}

function requireLogin(config) {
  if (!config.accessToken && !config.refreshToken) {
    throw new Error("尚未登录，请先运行：allroad login --url <地址> --username <用户名> --password <密码>");
  }
}

function shortId(id) {
  return String(id || "").slice(0, 8);
}

async function findAgent(client, key) {
  const agents = await client.request("GET", "/v1/agents");
  const k = String(key || "").trim();
  const lower = k.toLowerCase();
  const found =
    agents.find((a) => a.id === k) ||
    agents.find((a) => a.name.toLowerCase() === lower) ||
    agents.find((a) => a.name.toLowerCase().includes(lower));
  if (!found) {
    const names = agents.map((a) => a.name).join("、") || "（无）";
    throw new Error(`未找到智能体「${k}」，可用智能体：${names}`);
  }
  return found;
}

async function resolveTask(client, key) {
  const tasks = await client.request("GET", "/v1/tasks");
  const k = String(key || "").trim();
  const found =
    tasks.find((t) => t.id === k) ||
    tasks.find((t) => t.id.startsWith(k)) ||
    tasks.find((t) => t.name === k) ||
    tasks.find((t) => t.name.includes(k));
  if (!found) throw new Error(`未找到任务「${k}」，可先运行 allroad task 查看列表`);
  return found;
}

export async function cmdLogin(ctx) {
  const { config, flags, saveConfig } = ctx;
  const baseUrl = String(flags.url || process.env.ALLROAD_URL || config.baseUrl).replace(/\/+$/, "");
  const username = flags.username || flags.u || process.env.ALLROAD_USER;
  let password = flags.password || flags.p || process.env.ALLROAD_PASSWORD;
  if (!username) throw new Error("请提供 --username（或环境变量 ALLROAD_USER）");
  if (!password) {
    if (process.stdin.isTTY) password = await askHidden("密码: ");
    else throw new Error("请提供 --password（或环境变量 ALLROAD_PASSWORD）");
  }
  const client = new Client({ baseUrl });
  const pair = await client.request(
    "POST",
    "/v1/auth/login",
    {
      username: String(username),
      password: String(password),
      remember_me: true,
      device_name: deviceName(),
      platform: "cli",
      token_mode: "bearer",
      ...(flags.totp ? { totp_code: String(flags.totp) } : {}),
    },
    { auth: false },
  );
  config.baseUrl = baseUrl;
  config.accessToken = pair.access_token;
  config.refreshToken = pair.refresh_token || null;
  saveConfig();
  client.setTokens(pair);
  const me = await client.request("GET", "/v1/me");
  config.user = me;
  saveConfig();
  if (ctx.json) {
    console.log(JSON.stringify({ baseUrl, user: me }, null, 2));
    return;
  }
  console.log(`已登录：${me.username} @ ${baseUrl}`);
  console.log(`令牌已保存到 ${configPath()}（仅当前用户可读）`);
}

export async function cmdLogout(ctx) {
  const { client, config } = ctx;
  if (config.refreshToken) {
    try {
      await client.request("POST", "/v1/auth/logout", { refresh_token: config.refreshToken }, { auth: false });
    } catch {
      // 忽略：本地仍清理凭据
    }
  }
  clearAuth(config);
  console.log("已退出登录并清理本地凭据");
}

export async function cmdStatus(ctx) {
  const { client, config, json } = ctx;
  requireLogin(config);
  const me = await client.request("GET", "/v1/me");
  let agentName = null;
  if (config.currentAgentId) {
    try {
      const agents = await client.request("GET", "/v1/agents");
      const a = agents.find((x) => x.id === config.currentAgentId);
      agentName = a ? a.name : null;
      if (!a) {
        config.currentAgentId = null;
        ctx.saveConfig();
      }
    } catch {
      agentName = null;
    }
  }
  if (json) {
    console.log(
      JSON.stringify(
        { baseUrl: config.baseUrl, user: me, currentAgentId: config.currentAgentId, currentAgent: agentName, currentConversationId: config.currentConversationId },
        null,
        2,
      ),
    );
    return;
  }
  console.log(`服务器：${config.baseUrl}`);
  console.log(`用户：${me.username}（${me.status}）`);
  console.log(`当前智能体：${agentName || "默认智能体"}${config.currentAgentId ? ` (${shortId(config.currentAgentId)})` : ""}`);
  console.log(`当前会话：${config.currentConversationId || "—"}`);
  console.log(`配置文件：${configPath()}`);
}

export async function cmdAgents(ctx) {
  const { client, config, positionals, flags, json, saveConfig } = ctx;
  requireLogin(config);
  const sub = positionals[0] || "list";

  if (sub === "list") {
    const agents = await client.request("GET", "/v1/agents");
    if (json) {
      console.log(JSON.stringify(agents, null, 2));
      return;
    }
    if (agents.length === 0) {
      console.log("还没有智能体，可用 allroad agents create --name <名称> --prompt <系统提示词> 创建");
      return;
    }
    for (const a of agents) {
      const mark = a.id === config.currentAgentId ? "*" : " ";
      const tools = (a.tool_allowlist || []).length ? ` · 工具:${a.tool_allowlist.join(",")}` : "";
      console.log(`${mark} ${shortId(a.id)}  ${a.name}${a.description ? ` — ${truncate(a.description, 50)}` : ""}${tools}`);
    }
    return;
  }

  if (sub === "use") {
    const key = positionals[1];
    if (!key) throw new Error("用法：allroad agents use <名称|ID>");
    const agent = await findAgent(client, key);
    config.currentAgentId = agent.id;
    saveConfig();
    console.log(`当前智能体已切换为：${agent.name}（${shortId(agent.id)}）`);
    return;
  }

  if (sub === "create") {
    const name = flags.name;
    const prompt = flags.prompt;
    if (!name || !prompt) throw new Error('用法：allroad agents create --name <名称> --prompt <系统提示词> [--description <简介>] [--tools calc,kb_retrieve]');
    const tools = flags.tools ? String(flags.tools).split(",").map((s) => s.trim()).filter(Boolean) : [];
    const body = {
      name: String(name),
      system_prompt: String(prompt),
      description: flags.description ? String(flags.description) : null,
      tool_allowlist: tools,
    };
    const agent = await client.request("POST", "/v1/agents", body);
    if (json) {
      console.log(JSON.stringify(agent, null, 2));
      return;
    }
    console.log(`已创建智能体：${agent.name}（${shortId(agent.id)}）`);
    console.log(`可用 allroad agents use ${agent.name} 设为当前智能体`);
    return;
  }

  if (sub === "delete") {
    const key = positionals[1];
    if (!key) throw new Error("用法：allroad agents delete <名称|ID>");
    const agent = await findAgent(client, key);
    await client.request("DELETE", `/v1/agents/${agent.id}`);
    if (config.currentAgentId === agent.id) {
      config.currentAgentId = null;
      saveConfig();
    }
    console.log(`已删除智能体：${agent.name}`);
    return;
  }

  throw new Error(`未知的 agents 子命令：${sub}（支持 list / use / create / delete）`);
}

export async function cmdSkills(ctx) {
  const { client, config, json } = ctx;
  requireLogin(config);
  const skills = await client.request("GET", "/v1/skills");
  if (json) {
    console.log(JSON.stringify(skills, null, 2));
    return;
  }
  if (skills.length === 0) {
    console.log("还没有技能（可在 Web 端「技能」页面创建）");
    return;
  }
  for (const s of skills) {
    console.log(`${shortId(s.id)}  ${s.name}${s.description ? ` — ${truncate(s.description, 60)}` : ""}${s.enabled ? "" : " [已停用]"}`);
  }
}

export async function cmdTasks(ctx) {
  const { client, config, positionals, flags, json, saveConfig } = ctx;
  requireLogin(config);
  const sub = positionals[0] || "list";

  if (sub === "list") {
    const tasks = await client.request("GET", "/v1/tasks");
    if (json) {
      console.log(JSON.stringify(tasks, null, 2));
      return;
    }
    if (tasks.length === 0) {
      console.log('还没有定时任务，可用 allroad task create --name 早报 --prompt "总结今天新闻" --daily 09:00 创建');
      return;
    }
    for (const t of tasks) {
      console.log(`[${shortId(t.id)}] ${fmtTask(t)}`);
      console.log("");
    }
    return;
  }

  if (sub === "create") {
    if (!flags.name || !flags.prompt) {
      throw new Error('用法：allroad task create --name <名称> --prompt <提示词> (--every 30m | --daily 09:00 | --weekly 1,3,5@09:00 | --cron "0 9 * * *") [--agent <名称|ID>]');
    }
    const schedule = buildScheduleInput(flags);
    let agentId = null;
    if (flags.agent) {
      const agent = await findAgent(client, flags.agent);
      agentId = agent.id;
    } else if (config.currentAgentId) {
      try {
        const agents = await client.request("GET", "/v1/agents");
        if (agents.some((a) => a.id === config.currentAgentId)) agentId = config.currentAgentId;
      } catch {
        agentId = null;
      }
    }
    const body = {
      name: String(flags.name),
      prompt: String(flags.prompt),
      agent_id: agentId,
      timezone: flags.tz ? String(flags.tz) : "Asia/Shanghai",
      enabled: !flags.disabled,
      ...schedule,
    };
    const task = await client.request("POST", "/v1/tasks", body);
    if (json) {
      console.log(JSON.stringify(task, null, 2));
      return;
    }
    console.log(`已创建定时任务：${task.name}（${shortId(task.id)}）`);
    console.log(`调度：${describeSchedule(task)}（${task.timezone}）· 下次运行：${fmtTime(task.next_run_at)}`);
    return;
  }

  if (sub === "run") {
    const key = positionals[1];
    if (!key) throw new Error("用法：allroad task run <ID前缀|名称> [--wait]");
    const task = await resolveTask(client, key);
    const run = await client.request("POST", `/v1/tasks/${task.id}/run`, {});
    console.log(`已触发运行：${task.name}（run ${shortId(run.id)}，会话 ${shortId(run.conversation_id)}）`);
    if (!flags.wait) return;
    const deadline = Date.now() + 120000;
    while (Date.now() < deadline) {
      await new Promise((r) => setTimeout(r, 2000));
      const runs = await client.request("GET", `/v1/tasks/${task.id}/runs`);
      const current = runs.find((r) => r.id === run.id);
      if (current && current.status !== "running") {
        console.log(`运行结束：${statusLabel(current.status)}`);
        if (current.result?.preview) console.log(`回复摘要：${current.result.preview}`);
        if (current.error) console.log(`错误：${current.error}`);
        return;
      }
    }
    console.log("等待超时（120 秒），可稍后用 allroad task runs 查看结果");
    return;
  }

  if (sub === "runs") {
    const key = positionals[1];
    if (!key) throw new Error("用法：allroad task runs <ID前缀|名称>");
    const task = await resolveTask(client, key);
    const runs = await client.request("GET", `/v1/tasks/${task.id}/runs`);
    if (json) {
      console.log(JSON.stringify(runs, null, 2));
      return;
    }
    if (runs.length === 0) {
      console.log("暂无运行记录");
      return;
    }
    for (const r of runs) {
      console.log(`${fmtTime(r.started_at)}  [${statusLabel(r.status)}]  会话 ${shortId(r.conversation_id)}`);
      if (r.result?.preview) console.log(`  回复摘要：${truncate(r.result.preview, 120)}`);
      if (r.error) console.log(`  错误：${r.error}`);
    }
    return;
  }

  if (sub === "delete") {
    const key = positionals[1];
    if (!key) throw new Error("用法：allroad task delete <ID前缀|名称>");
    const task = await resolveTask(client, key);
    await client.request("DELETE", `/v1/tasks/${task.id}`);
    console.log(`已删除定时任务：${task.name}`);
    return;
  }

  if (sub === "enable" || sub === "disable") {
    const key = positionals[1];
    if (!key) throw new Error(`用法：allroad task ${sub} <ID前缀|名称>`);
    const task = await resolveTask(client, key);
    const updated = await client.request("PATCH", `/v1/tasks/${task.id}`, { enabled: sub === "enable" });
    saveConfig();
    console.log(`任务「${updated.name}」已${updated.enabled ? "启用" : "停用"}${updated.enabled ? `，下次运行：${fmtTime(updated.next_run_at)}` : ""}`);
    return;
  }

  throw new Error(`未知的 task 子命令：${sub}（支持 list / create / run / runs / delete / enable / disable）`);
}

export async function cmdSync(ctx) {
  const { client, config, positionals, flags, json } = ctx;
  requireLogin(config);
  const sub = positionals[0] || "status";

  if (sub === "status") {
    const me = await client.request("GET", "/v1/me");
    const data = await client.request("GET", "/v1/conversations?limit=5");
    const latest = data.items?.[0];
    if (json) {
      console.log(JSON.stringify({ user: me, recent: data.items }, null, 2));
      return;
    }
    console.log(`服务器：${config.baseUrl} · 用户：${me.username}`);
    console.log(`最近会话：${data.items?.length || 0} 条已加载`);
    if (latest) console.log(`最新：${latest.title}（${fmtTime(latest.updated_at)}）`);
    return;
  }

  if (sub === "pull") {
    const limit = Math.max(1, Math.min(100, Number(flags.limit || 15)));
    const data = await client.request("GET", `/v1/conversations?limit=${limit}`);
    const items = data.items || [];
    if (json) {
      console.log(JSON.stringify(items, null, 2));
      return;
    }
    if (items.length === 0) {
      console.log("暂无会话");
      return;
    }
    let currentDay = "";
    for (const c of items) {
      const d = new Date(c.updated_at || c.created_at);
      const day = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
      if (day !== currentDay) {
        currentDay = day;
        console.log(`\n${day}`);
      }
      console.log(`  ${shortId(c.id)}  ${fmtTime(c.updated_at)}  ${truncate(c.title || "新会话", 40)}`);
    }
    return;
  }

  throw new Error(`未知的 sync 子命令：${sub}（支持 status / pull）`);
}

function pollReply(client, conversationId, onDone) {
  let stopped = false;
  const stop = () => {
    stopped = true;
  };
  (async () => {
    const deadline = Date.now() + 90000;
    while (!stopped && Date.now() < deadline) {
      await new Promise((r) => setTimeout(r, 1500));
      if (stopped) return;
      try {
        const msgs = await client.request("GET", `/v1/conversations/${conversationId}/messages`);
        const assistants = msgs.filter((m) => m.role === "assistant");
        if (assistants.length > 0) {
          process.stdout.write(`${assistants[assistants.length - 1].content || ""}\n`);
          stop();
          onDone(0);
          return;
        }
      } catch {
        // 忽略轮询错误
      }
    }
    if (!stopped) onDone(1);
  })();
  return stop;
}

function sendAndStream(client, conversationId, content, { timeoutMs = 120000 } = {}) {
  return new Promise((resolve) => {
    let settled = false;
    let streamed = false;
    let ws = null;
    let timer = null;
    let stopPoll = null;
    const finish = (code = 0) => {
      if (settled) return;
      settled = true;
      if (timer) clearTimeout(timer);
      if (stopPoll) stopPoll();
      if (ws) {
        try {
          ws.close();
        } catch {
          // ignore
        }
      }
      resolve(code);
    };
    timer = setTimeout(() => {
      process.stdout.write("\n[超时] 等待回复超过 120 秒\n");
      finish(1);
    }, timeoutMs);

    const handleEvent = (raw) => {
      let ev;
      try {
        ev = JSON.parse(String(raw));
      } catch {
        return;
      }
      const p = ev.payload || {};
      if (p.conversation_id !== conversationId) return;
      if (ev.type === "message.delta" && p.delta) {
        streamed = true;
        process.stdout.write(p.delta);
      } else if (ev.type === "message.created" && p.message?.role === "assistant") {
        if (!streamed) process.stdout.write(p.message.content || "");
        process.stdout.write("\n");
        finish(0);
      } else if (ev.type === "agent.status") {
        if (p.status === "error") {
          process.stdout.write(`\n[模型错误] ${p.detail || "MODEL_NOT_AVAILABLE"}\n`);
          finish(1);
        } else if (p.status === "canceled") {
          process.stdout.write("\n[已取消]\n");
          finish(0);
        }
      }
    };

    const start = async () => {
      if (typeof WebSocket === "function") {
        const url = client.wsUrl(`/v1/stream?token=${encodeURIComponent(client.accessToken)}&cursor=${10 ** 12}`);
        try {
          ws = new WebSocket(url);
          await new Promise((res, rej) => {
            const to = setTimeout(() => rej(new Error("ws timeout")), 5000);
            ws.addEventListener("open", () => {
              clearTimeout(to);
              res();
            }, { once: true });
            ws.addEventListener("error", () => {
              clearTimeout(to);
              rej(new Error("ws error"));
            }, { once: true });
          });
          ws.addEventListener("message", (e) => handleEvent(e.data));
        } catch {
          if (ws) {
            try {
              ws.close();
            } catch {
              // ignore
            }
          }
          ws = null;
        }
      }
      try {
        await client.request("POST", `/v1/conversations/${conversationId}/messages`, { content });
      } catch (err) {
        console.error(`\n发送失败：${err.message}`);
        finish(1);
        return;
      }
      if (!ws) stopPoll = pollReply(client, conversationId, finish);
    };
    void start();
  });
}

async function createConversation(client, agentId) {
  const body = agentId ? { agent_id: agentId } : {};
  return client.request("POST", "/v1/conversations", body);
}

export async function cmdChat(ctx) {
  const { client, config, flags, saveConfig } = ctx;
  requireLogin(config);

  let agentId = null;
  if (flags.agent) {
    const agent = await findAgent(client, flags.agent);
    agentId = agent.id;
    config.currentAgentId = agent.id;
    saveConfig();
  } else if (config.currentAgentId) {
    try {
      const agents = await client.request("GET", "/v1/agents");
      if (agents.some((a) => a.id === config.currentAgentId)) agentId = config.currentAgentId;
    } catch {
      agentId = null;
    }
  }

  let conversationId = flags.conversation ? String(flags.conversation) : null;
  if (!conversationId && !flags.new && config.currentConversationId && !flags.agent) {
    conversationId = config.currentConversationId;
  }
  if (!conversationId) {
    const conv = await createConversation(client, agentId);
    conversationId = conv.id;
    config.currentConversationId = conversationId;
    saveConfig();
    console.log(`新会话 ${shortId(conversationId)} 已创建${agentId ? "（已绑定智能体）" : ""}`);
  }

  if (flags.message) {
    await sendAndStream(client, conversationId, String(flags.message));
    return;
  }

  const interactive = Boolean(process.stdin.isTTY);
  if (interactive) {
    console.log("进入对话模式（输入 /help 查看命令，/exit 退出）");
  }
  const rl = readline.createInterface({ input: process.stdin, output: process.stdout, terminal: interactive });
  if (interactive) rl.setPrompt("你> ");
  if (interactive) rl.prompt();

  for await (const rawLine of rl) {
    const line = String(rawLine).trim();
    if (!line) {
      if (interactive) rl.prompt();
      continue;
    }
    if (line === "/exit" || line === "/quit") break;
    if (line === "/help") {
      console.log("命令：/new 新会话  /agent <名称> 切换智能体  /agents 智能体列表  /skills 技能列表  /task 定时任务  /sync 同步状态  /history 最近消息  /exit 退出");
      if (interactive) rl.prompt();
      continue;
    }
    if (line === "/new") {
      const conv = await createConversation(client, agentId);
      conversationId = conv.id;
      config.currentConversationId = conversationId;
      saveConfig();
      console.log(`已创建新会话 ${shortId(conversationId)}`);
      if (interactive) rl.prompt();
      continue;
    }
    if (line.startsWith("/agent")) {
      const arg = line.slice("/agent".length).trim();
      if (!arg) {
        console.log(`当前智能体：${agentId || "默认智能体"}`);
      } else {
        try {
          const agent = await findAgent(client, arg);
          agentId = agent.id;
          config.currentAgentId = agentId;
          saveConfig();
          console.log(`当前智能体已切换为：${agent.name}（新消息将按该智能体回复；建议 /new 开新会话）`);
        } catch (err) {
          console.log(err.message);
        }
      }
      if (interactive) rl.prompt();
      continue;
    }
    if (line === "/agents") {
      await cmdAgents({ ...ctx, positionals: ["list"], flags: {} });
      if (interactive) rl.prompt();
      continue;
    }
    if (line === "/skills" || line === "/skill list") {
      await cmdSkills({ ...ctx, positionals: ["list"], flags: {} });
      if (interactive) rl.prompt();
      continue;
    }
    if (line === "/task" || line === "/task list") {
      await cmdTasks({ ...ctx, positionals: ["list"], flags: {} });
      if (interactive) rl.prompt();
      continue;
    }
    if (line === "/sync" || line === "/sync status") {
      await cmdSync({ ...ctx, positionals: ["status"], flags: {} });
      if (interactive) rl.prompt();
      continue;
    }
    if (line === "/history") {
      const msgs = await client.request("GET", `/v1/conversations/${conversationId}/messages`);
      for (const m of msgs.slice(-10)) {
        const who = m.role === "user" ? "你" : m.role === "assistant" ? "助手" : m.role;
        console.log(`[${who}] ${truncate(m.content, 120)}`);
      }
      if (interactive) rl.prompt();
      continue;
    }
    await sendAndStream(client, conversationId, line);
    if (interactive) rl.prompt();
  }
  rl.close();
}
