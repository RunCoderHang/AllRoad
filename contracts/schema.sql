-- ============================================================================
-- AllRoad 数据模型 DDL（设计契约 v0.6）
-- 目标数据库：PostgreSQL 16 + pgvector
-- v0.5 变更：新增多智能体三表（agents / skills / agent_skills），
--           conversations 增加 agent_id（会话归属智能体）。
-- v0.6 变更（原型-契约对齐审查修复）：
--   * messages 增加 metadata jsonb（来源引用 sources / reply_to 等结构化信息）
--   * 新增 user_agent_favorites（智能体收藏，含系统智能体）
--   * knowledge_connectors.config 注明 selected_members 存放位置
-- 说明：本文件是「数据设计契约」，用于评审与后续迁移（Alembic）参考，
--       不包含任何业务实现逻辑。
-- 关键约定：
--   * 主键统一 UUID（gen_random_uuid）
--   * 时间统一 timestamptz
--   * 用户内事件全局序号 event_log.seq（由 users.event_seq 原子自增分配）
--   * 会话内消息序号 messages.seq（会话内自增）
--   * 核心用户数据表启用 RLS，依赖会话级变量 app.user_id
-- ============================================================================

BEGIN;

CREATE EXTENSION IF NOT EXISTS pgcrypto;   -- gen_random_uuid()
CREATE EXTENSION IF NOT EXISTS citext;     -- 大小写不敏感邮箱
CREATE EXTENSION IF NOT EXISTS vector;     -- pgvector 记忆向量

-- ----------------------------------------------------------------------------
-- 枚举类型
-- ----------------------------------------------------------------------------
CREATE TYPE user_role          AS ENUM ('admin', 'member');
CREATE TYPE user_status        AS ENUM ('active', 'disabled', 'pending');
CREATE TYPE device_platform    AS ENUM ('web', 'cli', 'ios', 'macos');
CREATE TYPE message_role       AS ENUM ('user', 'assistant', 'system', 'tool');
CREATE TYPE task_status        AS ENUM ('queued', 'running', 'succeeded', 'failed', 'canceled');
CREATE TYPE connector_type     AS ENUM ('ragflow', 'dify', 'fastgpt', 'qanything', 'custom');
CREATE TYPE connector_visibility AS ENUM ('all_members', 'selected');
CREATE TYPE visibility_scope   AS ENUM ('private', 'team', 'system'); -- 智能体/技能可见性

-- ----------------------------------------------------------------------------
-- 用户 / 权限
-- ----------------------------------------------------------------------------
CREATE TABLE users (
    id             uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    email          citext      NOT NULL UNIQUE,
    password_hash  text        NOT NULL,
    role           user_role   NOT NULL DEFAULT 'member',
    status         user_status NOT NULL DEFAULT 'active',
    event_seq      bigint      NOT NULL DEFAULT 0,   -- 用户内事件序号游标
    created_at     timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz NOT NULL DEFAULT now()
);
COMMENT ON COLUMN users.event_seq IS '用户内全局事件序号游标；事务内 UPDATE ... RETURNING 原子分配';

CREATE TABLE invitations (
    id           uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    email        citext      NOT NULL,
    role         user_role   NOT NULL DEFAULT 'member',
    token_hash   text        NOT NULL,
    invited_by   uuid        NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at   timestamptz NOT NULL,
    accepted_at  timestamptz,
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_invitations_email      ON invitations (email);
CREATE INDEX idx_invitations_expires_at ON invitations (expires_at);

CREATE TABLE audit_logs (
    id             uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    actor_user_id  uuid        REFERENCES users(id) ON DELETE SET NULL,
    action         text        NOT NULL,          -- 如 user.invite / connector.update
    target         text,                          -- 目标标识
    meta           jsonb       NOT NULL DEFAULT '{}',
    ip             inet,
    created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_audit_actor_time ON audit_logs (actor_user_id, created_at DESC);
CREATE INDEX idx_audit_action_time ON audit_logs (action, created_at DESC);

-- ----------------------------------------------------------------------------
-- 设备 / 登录会话
-- ----------------------------------------------------------------------------
CREATE TABLE devices (
    id           uuid            PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id      uuid            NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name         text            NOT NULL,
    platform     device_platform NOT NULL,
    last_seen_at timestamptz,
    revoked      boolean         NOT NULL DEFAULT false,
    created_at   timestamptz     NOT NULL DEFAULT now()
);
CREATE INDEX idx_devices_user ON devices (user_id);

CREATE TABLE sessions (
    id                 uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id            uuid        NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    device_id          uuid        REFERENCES devices(id) ON DELETE CASCADE,
    refresh_token_hash text        NOT NULL,
    expires_at         timestamptz NOT NULL,
    revoked            boolean     NOT NULL DEFAULT false,
    created_at         timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX idx_sessions_token ON sessions (refresh_token_hash);
CREATE INDEX idx_sessions_user ON sessions (user_id);

-- ----------------------------------------------------------------------------
-- 多模型管理（每用户自配）
-- ----------------------------------------------------------------------------
CREATE TABLE model_providers (
    id             uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_user_id  uuid        NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    type           text        NOT NULL,          -- openai/anthropic/huawei_maas/ollama/openai_compatible
    label          text,
    base_url       text        NOT NULL,
    credentials_enc text       NOT NULL,          -- 加密后的 API Key
    enabled        boolean     NOT NULL DEFAULT true,
    created_at     timestamptz NOT NULL DEFAULT now(),
    updated_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_providers_owner ON model_providers (owner_user_id);

CREATE TABLE models (
    id             uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    provider_id    uuid        NOT NULL REFERENCES model_providers(id) ON DELETE CASCADE,
    owner_user_id  uuid        NOT NULL REFERENCES users(id) ON DELETE CASCADE, -- 冗余，便于 RLS/查询
    model_key      text        NOT NULL,          -- 供应商标识，如 gpt-4o
    display_name   text,
    capabilities   text[]      NOT NULL DEFAULT '{}', -- chat/embedding/vision/tool_calling/long_context
    ctx_len        integer,
    price_in       numeric(12,6),
    price_out      numeric(12,6),
    enabled        boolean     NOT NULL DEFAULT true,
    created_at     timestamptz NOT NULL DEFAULT now(),
    UNIQUE (provider_id, model_key)
);
CREATE INDEX idx_models_owner ON models (owner_user_id);

CREATE TABLE model_bindings (
    id            uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id       uuid        NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    purpose       text        NOT NULL,           -- main/title/summary/memory_extract/embedding/tool_plan
    model_id      uuid        NOT NULL REFERENCES models(id) ON DELETE CASCADE,
    fallback_ids  uuid[]      NOT NULL DEFAULT '{}',
    params        jsonb       NOT NULL DEFAULT '{}',
    updated_at    timestamptz NOT NULL DEFAULT now(),
    UNIQUE (user_id, purpose)
);

-- ----------------------------------------------------------------------------
-- 多智能体 / 技能包（v0.5：智能体为一等公民；Skill 为独立可复用资源）
-- ----------------------------------------------------------------------------
CREATE TABLE agents (
    id               uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_user_id    uuid        NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name             text        NOT NULL,
    icon             text,                        -- emoji 或图标 URL（上传后存对象存储，本列存 URL）
    description      text,                        -- 一句话简介
    system_prompt    text        NOT NULL DEFAULT '',   -- 人设：角色设定
    tone             text,                        -- 语气：专业/友好/简洁
    opening          text,                        -- 开场白
    examples         jsonb       NOT NULL DEFAULT '[]',  -- 结构化示例（few-shot），见下方说明
    tool_allowlist   text[]      NOT NULL DEFAULT '{}',  -- 工具白名单；空数组=不允许任何工具
    kb_connector_ids uuid[]      NOT NULL DEFAULT '{}',  -- 绑定知识库连接器（逻辑引用，非 FK）
    default_model_id uuid        REFERENCES models(id) ON DELETE SET NULL, -- 默认模型（可空）
    params           jsonb       NOT NULL DEFAULT '{}',  -- {temperature, ctx_len, stream}
    visibility       visibility_scope NOT NULL DEFAULT 'private',
    enabled          boolean     NOT NULL DEFAULT true,
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now(),
    UNIQUE (owner_user_id, name)
);
CREATE INDEX idx_agents_owner ON agents (owner_user_id);
COMMENT ON COLUMN agents.examples IS
  '结构化示例数组：[{title, user, assistant, enabled, order}]；title 可空，enabled 单条启停，order 决定注入顺序';
COMMENT ON COLUMN agents.tool_allowlist IS
  '允许该智能体调用的工具名白名单（web_search/code_exec/kb_retrieve/http_fetch/file_io/mcp:*）；未列出的工具运行时禁用';

CREATE TABLE skills (
    id               uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_user_id    uuid        NOT NULL REFERENCES users(id) ON DELETE CASCADE, -- 系统 Skill 的 owner=创建它的管理员
    name             text        NOT NULL,
    description      text,
    system_prompt    text        NOT NULL DEFAULT '',
    examples         jsonb       NOT NULL DEFAULT '[]',  -- 结构化示例（同 agents.examples）
    tool_allowlist   text[]      NOT NULL DEFAULT '{}',
    kb_connector_ids uuid[]      NOT NULL DEFAULT '{}',
    model_id         uuid        REFERENCES models(id) ON DELETE SET NULL, -- NULL=继承智能体所选模型
    visibility       visibility_scope NOT NULL DEFAULT 'private',
    enabled          boolean     NOT NULL DEFAULT true,
    created_at       timestamptz NOT NULL DEFAULT now(),
    updated_at       timestamptz NOT NULL DEFAULT now(),
    UNIQUE (owner_user_id, name)
);
CREATE INDEX idx_skills_owner ON skills (owner_user_id);

CREATE TABLE agent_skills (
    agent_id  uuid NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
    skill_id  uuid NOT NULL REFERENCES skills(id) ON DELETE CASCADE,
    PRIMARY KEY (agent_id, skill_id)
);

-- 智能体收藏（v0.6：按收藏人隔离，可收藏系统智能体）
CREATE TABLE user_agent_favorites (
    user_id    uuid        NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    agent_id   uuid        NOT NULL REFERENCES agents(id) ON DELETE CASCADE,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, agent_id)
);
CREATE INDEX idx_agent_fav_agent ON user_agent_favorites (agent_id);

-- ----------------------------------------------------------------------------
-- 对话 / 消息 / 事件
-- ----------------------------------------------------------------------------
CREATE TABLE conversations (
    id         uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id    uuid        NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    agent_id   uuid        REFERENCES agents(id) ON DELETE SET NULL, -- 会话归属的智能体（可空=通用）
    title      text        NOT NULL DEFAULT '新会话',
    model_id   uuid        REFERENCES models(id) ON DELETE SET NULL, -- 会话级模型覆盖（可空）
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_conversations_user ON conversations (user_id, updated_at DESC);
CREATE INDEX idx_conversations_agent ON conversations (agent_id, updated_at DESC);

CREATE TABLE messages (
    id              uuid         PRIMARY KEY DEFAULT gen_random_uuid(),
    conversation_id uuid         NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    user_id         uuid         NOT NULL REFERENCES users(id) ON DELETE CASCADE, -- 冗余，便于 RLS
    role            message_role NOT NULL,
    content         text         NOT NULL DEFAULT '',
    metadata        jsonb        NOT NULL DEFAULT '{}', -- v0.6：来源引用(sources)/reply_to 等，结构化供前端渲染
    seq             bigint       NOT NULL,        -- 会话内序号
    created_at      timestamptz  NOT NULL DEFAULT now(),
    UNIQUE (conversation_id, seq)
);
CREATE INDEX idx_messages_conversation ON messages (conversation_id, seq);
CREATE INDEX idx_messages_user ON messages (user_id);

-- 事件日志（Outbox）：业务事务内写入，后台 Relayer 投递到 Redis Pub/Sub
CREATE TABLE event_log (
    id           uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id      uuid        NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    type         text        NOT NULL,           -- message.created / message.delta / ...
    payload      jsonb       NOT NULL,
    seq          bigint      NOT NULL,           -- 用户内全局序号
    created_at   timestamptz NOT NULL DEFAULT now(),
    delivered_at timestamptz,                    -- NULL 表示待投递
    UNIQUE (user_id, seq)
);
CREATE INDEX idx_event_outbox ON event_log (created_at) WHERE delivered_at IS NULL;
-- 生产环境建议：按月或按 user_id 哈希分区，并设保留窗口（30/90 天）。

-- ----------------------------------------------------------------------------
-- 长任务 / 工具调用
-- ----------------------------------------------------------------------------
CREATE TABLE tasks (
    id              uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         uuid        NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    conversation_id uuid        REFERENCES conversations(id) ON DELETE SET NULL,
    status          task_status NOT NULL DEFAULT 'queued',
    progress        smallint    NOT NULL DEFAULT 0,   -- 0-100
    result          jsonb,
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_tasks_user ON tasks (user_id, created_at DESC);

CREATE TABLE tool_runs (
    id          uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    message_id  uuid        REFERENCES messages(id) ON DELETE CASCADE,
    user_id     uuid        NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    tool_name   text        NOT NULL,
    args        jsonb       NOT NULL DEFAULT '{}',
    result      jsonb,
    status      text        NOT NULL DEFAULT 'pending',
    created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_tool_runs_message ON tool_runs (message_id);

-- ----------------------------------------------------------------------------
-- 长期记忆（向量）
-- ----------------------------------------------------------------------------
CREATE TABLE memories (
    id         uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id    uuid        NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind       text        NOT NULL DEFAULT 'fact',  -- fact/preference/...
    content    text        NOT NULL,
    embedding  vector(1536),                          -- 维度随默认 embedding 模型
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_memories_user ON memories (user_id);
CREATE INDEX idx_memories_embedding ON memories USING hnsw (embedding vector_cosine_ops);

-- ----------------------------------------------------------------------------
-- 外置知识库（管理员维护，系统级）
-- ----------------------------------------------------------------------------
CREATE TABLE knowledge_connectors (
    id              uuid                 PRIMARY KEY DEFAULT gen_random_uuid(),
    scope           text                 NOT NULL DEFAULT 'system',
    created_by      uuid                 REFERENCES users(id) ON DELETE SET NULL, -- 管理员
    type            connector_type       NOT NULL DEFAULT 'ragflow',
    name            text                 NOT NULL,
    endpoint        text,                                 -- 允许为空：部署地址预留
    credentials_enc text,                                 -- 允许为空：API Key 预留
    config          jsonb       NOT NULL DEFAULT '{}',  -- 含 selected_members（visibility='selected' 时的成员 uuid 清单）、top_k、similarity_threshold、timeout_ms 等
    visibility      connector_visibility NOT NULL DEFAULT 'all_members',
    enabled         boolean              NOT NULL DEFAULT false, -- 未配置完成前保持 false
    created_at      timestamptz          NOT NULL DEFAULT now(),
    updated_at      timestamptz          NOT NULL DEFAULT now()
);

CREATE TABLE knowledge_retrievals (
    id           uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id      uuid        REFERENCES users(id) ON DELETE CASCADE,
    connector_id uuid        REFERENCES knowledge_connectors(id) ON DELETE SET NULL,
    query        text        NOT NULL,
    top_k        integer,
    result_meta  jsonb,
    created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_knowledge_retrievals_user ON knowledge_retrievals (user_id, created_at DESC);

-- ----------------------------------------------------------------------------
-- updated_at 自动维护
-- ----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION set_updated_at() RETURNS trigger AS $$
BEGIN
    NEW.updated_at = now();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_users_updated_upd          BEFORE UPDATE ON users                 FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER trg_providers_updated_upd      BEFORE UPDATE ON model_providers       FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER trg_bindings_updated_upd       BEFORE UPDATE ON model_bindings        FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER trg_conversations_updated_upd  BEFORE UPDATE ON conversations         FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER trg_tasks_updated_upd          BEFORE UPDATE ON tasks                 FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER trg_memories_updated_upd       BEFORE UPDATE ON memories              FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER trg_connectors_updated_upd     BEFORE UPDATE ON knowledge_connectors  FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER trg_agents_updated_upd         BEFORE UPDATE ON agents                FOR EACH ROW EXECUTE FUNCTION set_updated_at();
CREATE TRIGGER trg_skills_updated_upd         BEFORE UPDATE ON skills                FOR EACH ROW EXECUTE FUNCTION set_updated_at();

-- ----------------------------------------------------------------------------
-- 行级安全（RLS）
-- 应用在每个事务开始执行：SET LOCAL app.user_id = '<uuid>';
-- 未设置时 current_setting 返回 NULL，策略不命中 => 默认拒绝（安全）。
-- 说明：管理员接口对「用户/邀请/审计/连接器」通过受控的高权限连接操作，
--       默认也不允许跨用户读取他人 messages / memories（隐私保护）。
-- ----------------------------------------------------------------------------
ALTER TABLE devices            ENABLE ROW LEVEL SECURITY;
ALTER TABLE sessions           ENABLE ROW LEVEL SECURITY;
ALTER TABLE conversations      ENABLE ROW LEVEL SECURITY;
ALTER TABLE messages           ENABLE ROW LEVEL SECURITY;
ALTER TABLE event_log          ENABLE ROW LEVEL SECURITY;
ALTER TABLE tasks              ENABLE ROW LEVEL SECURITY;
ALTER TABLE tool_runs          ENABLE ROW LEVEL SECURITY;
ALTER TABLE memories           ENABLE ROW LEVEL SECURITY;
ALTER TABLE model_providers    ENABLE ROW LEVEL SECURITY;
ALTER TABLE models             ENABLE ROW LEVEL SECURITY;
ALTER TABLE model_bindings     ENABLE ROW LEVEL SECURITY;
ALTER TABLE agents             ENABLE ROW LEVEL SECURITY;
ALTER TABLE skills             ENABLE ROW LEVEL SECURITY;
ALTER TABLE agent_skills       ENABLE ROW LEVEL SECURITY;
ALTER TABLE user_agent_favorites ENABLE ROW LEVEL SECURITY;

CREATE POLICY p_devices_owner       ON devices         USING (user_id = current_setting('app.user_id', true)::uuid) WITH CHECK (user_id = current_setting('app.user_id', true)::uuid);
CREATE POLICY p_sessions_owner      ON sessions        USING (user_id = current_setting('app.user_id', true)::uuid) WITH CHECK (user_id = current_setting('app.user_id', true)::uuid);
CREATE POLICY p_conversations_owner ON conversations   USING (user_id = current_setting('app.user_id', true)::uuid) WITH CHECK (user_id = current_setting('app.user_id', true)::uuid);
CREATE POLICY p_messages_owner      ON messages        USING (user_id = current_setting('app.user_id', true)::uuid) WITH CHECK (user_id = current_setting('app.user_id', true)::uuid);
CREATE POLICY p_event_log_owner     ON event_log       USING (user_id = current_setting('app.user_id', true)::uuid) WITH CHECK (user_id = current_setting('app.user_id', true)::uuid);
CREATE POLICY p_tasks_owner         ON tasks           USING (user_id = current_setting('app.user_id', true)::uuid) WITH CHECK (user_id = current_setting('app.user_id', true)::uuid);
CREATE POLICY p_tool_runs_owner     ON tool_runs       USING (user_id = current_setting('app.user_id', true)::uuid) WITH CHECK (user_id = current_setting('app.user_id', true)::uuid);
CREATE POLICY p_memories_owner      ON memories        USING (user_id = current_setting('app.user_id', true)::uuid) WITH CHECK (user_id = current_setting('app.user_id', true)::uuid);
CREATE POLICY p_providers_owner     ON model_providers USING (owner_user_id = current_setting('app.user_id', true)::uuid) WITH CHECK (owner_user_id = current_setting('app.user_id', true)::uuid);
CREATE POLICY p_models_owner        ON models          USING (owner_user_id = current_setting('app.user_id', true)::uuid) WITH CHECK (owner_user_id = current_setting('app.user_id', true)::uuid);
CREATE POLICY p_bindings_owner      ON model_bindings  USING (user_id = current_setting('app.user_id', true)::uuid) WITH CHECK (user_id = current_setting('app.user_id', true)::uuid);

-- 智能体/技能：读（SELECT）允许 owner 或 team/system 共享；写（INSERT/UPDATE/DELETE）仅 owner。
-- RLS 多策略为 OR 语义：SELECT 时两策略任一命中即可；写操作仅命中 write 策略。
CREATE POLICY p_agents_read  ON agents FOR SELECT
    USING (owner_user_id = current_setting('app.user_id', true)::uuid OR visibility IN ('team', 'system'));
CREATE POLICY p_agents_write ON agents FOR ALL
    USING (owner_user_id = current_setting('app.user_id', true)::uuid)
    WITH CHECK (owner_user_id = current_setting('app.user_id', true)::uuid);

CREATE POLICY p_skills_read  ON skills FOR SELECT
    USING (owner_user_id = current_setting('app.user_id', true)::uuid OR visibility IN ('team', 'system'));
CREATE POLICY p_skills_write ON skills FOR ALL
    USING (owner_user_id = current_setting('app.user_id', true)::uuid)
    WITH CHECK (owner_user_id = current_setting('app.user_id', true)::uuid);

-- 智能体-技能关联：经所挂智能体的可见性判定（读/写均需该智能体对当前用户可见或其 owner）
CREATE POLICY p_agent_skills_access ON agent_skills USING (
    EXISTS (SELECT 1 FROM agents a
            WHERE a.id = agent_id
              AND (a.owner_user_id = current_setting('app.user_id', true)::uuid
                   OR a.visibility IN ('team', 'system')))
);
CREATE POLICY p_favorites_owner ON user_agent_favorites USING (user_id = current_setting('app.user_id', true)::uuid) WITH CHECK (user_id = current_setting('app.user_id', true)::uuid);

-- ----------------------------------------------------------------------------
-- 幂等键（发送消息等写操作去重）
-- ----------------------------------------------------------------------------
CREATE TABLE idempotency_keys (
    user_id      uuid        NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    key          uuid        NOT NULL,           -- 客户端生成的幂等键（UUIDv4）
    request_hash text        NOT NULL,           -- 请求体哈希，冲突时校验
    status_code  integer     NOT NULL,
    response     jsonb,
    created_at   timestamptz NOT NULL DEFAULT now(),
    expires_at   timestamptz NOT NULL,           -- 默认 now()+24h，定时清理
    PRIMARY KEY (user_id, key)
);
CREATE INDEX idx_idempotency_expires ON idempotency_keys (expires_at);

-- ----------------------------------------------------------------------------
-- 用量明细（支撑用量/成本看板）
-- ----------------------------------------------------------------------------
CREATE TABLE usage_records (
    id                uuid          PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id           uuid          NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    model_id          uuid          REFERENCES models(id) ON DELETE SET NULL,
    conversation_id   uuid          REFERENCES conversations(id) ON DELETE SET NULL,
    purpose           text,                        -- main/summary/embedding/...
    prompt_tokens     integer       NOT NULL DEFAULT 0,
    completion_tokens integer       NOT NULL DEFAULT 0,
    cost              numeric(14,6) NOT NULL DEFAULT 0,
    created_at        timestamptz   NOT NULL DEFAULT now()
);
CREATE INDEX idx_usage_user_time  ON usage_records (user_id, created_at DESC);
CREATE INDEX idx_usage_model_time ON usage_records (model_id, created_at DESC);

ALTER TABLE idempotency_keys ENABLE ROW LEVEL SECURITY;
ALTER TABLE usage_records    ENABLE ROW LEVEL SECURITY;
CREATE POLICY p_idempotency_owner ON idempotency_keys USING (user_id = current_setting('app.user_id', true)::uuid) WITH CHECK (user_id = current_setting('app.user_id', true)::uuid);
CREATE POLICY p_usage_owner       ON usage_records    USING (user_id = current_setting('app.user_id', true)::uuid) WITH CHECK (user_id = current_setting('app.user_id', true)::uuid);

-- ----------------------------------------------------------------------------
-- 用量汇总物化视图（Celery beat 每小时 CONCURRENTLY 刷新）
-- 注意：物化视图不支持 RLS，查询时须在应用层按 user_id 过滤（管理员看全站）。
-- ----------------------------------------------------------------------------
CREATE MATERIALIZED VIEW mv_usage_daily AS
SELECT user_id,
       date_trunc('day', created_at)::date AS day,
       count(*)                            AS requests,
       sum(prompt_tokens)                  AS prompt_tokens,
       sum(completion_tokens)              AS completion_tokens,
       sum(cost)                           AS cost
FROM usage_records
GROUP BY user_id, date_trunc('day', created_at)::date;
CREATE UNIQUE INDEX uq_mv_usage_daily ON mv_usage_daily (user_id, day);

CREATE MATERIALIZED VIEW mv_usage_by_model AS
SELECT user_id,
       model_id,
       date_trunc('day', created_at)::date AS day,
       count(*)                            AS requests,
       sum(prompt_tokens)                  AS prompt_tokens,
       sum(completion_tokens)              AS completion_tokens,
       sum(cost)                           AS cost
FROM usage_records
GROUP BY user_id, model_id, date_trunc('day', created_at)::date;
CREATE UNIQUE INDEX uq_mv_usage_by_model ON mv_usage_by_model (user_id, model_id, day);

COMMIT;