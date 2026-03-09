#!/bin/bash
# ══════════════════════════════════════════════════════════════
# 三省六部 · 教育版 · OpenClaw Multi-Agent System 一键安装脚本
# 适用于：初中班主任 + 历史任课老师
# ══════════════════════════════════════════════════════════════
set -e

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OC_HOME="$HOME/.openclaw"
OC_CFG="$OC_HOME/openclaw.json"

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; BLUE='\033[0;34m'; NC='\033[0m'

banner() {
  echo ""
  echo -e "${BLUE}╔══════════════════════════════════════════════╗${NC}"
  echo -e "${BLUE}║  🏛️  三省六部 · 教育版                       ║${NC}"
  echo -e "${BLUE}║  初中班主任 + 历史老师 AI 多 Agent 系统        ║${NC}"
  echo -e "${BLUE}║  安装向导                                     ║${NC}"
  echo -e "${BLUE}╚══════════════════════════════════════════════╝${NC}"
  echo ""
}

log()   { echo -e "${GREEN}✅ $1${NC}"; }
warn()  { echo -e "${YELLOW}⚠️  $1${NC}"; }
error() { echo -e "${RED}❌ $1${NC}"; }
info()  { echo -e "${BLUE}ℹ️  $1${NC}"; }

# ── Step 0: 依赖检查 ──────────────────────────────────────────
check_deps() {
  info "检查依赖..."

  if ! command -v openclaw &>/dev/null; then
    error "未找到 openclaw CLI。请先安装 OpenClaw: https://openclaw.ai"
    exit 1
  fi
  log "OpenClaw CLI: $(openclaw --version 2>/dev/null || echo 'OK')"

  if ! command -v python3 &>/dev/null; then
    error "未找到 python3"
    exit 1
  fi
  log "Python3: $(python3 --version)"

  if [ ! -f "$OC_CFG" ]; then
    error "未找到 openclaw.json。请先运行 openclaw 完成初始化。"
    exit 1
  fi
  log "openclaw.json: $OC_CFG"
}

# ── Step 1: 备份 ──────────────────────────────────────────────
backup_config() {
  info "备份当前配置..."
  BACKUP_DIR="$OC_HOME/backups/pre-edu-$(date +%Y%m%d-%H%M%S)"
  mkdir -p "$BACKUP_DIR"
  cp "$OC_CFG" "$BACKUP_DIR/openclaw.json"
  log "已备份到: $BACKUP_DIR/openclaw.json"
}

# ── Step 2: 创建 Workspace 并部署 SOUL.md ─────────────────────
create_workspaces() {
  info "创建教育版 Agent Workspace..."

  AGENTS="taizi zhongshu menxia shangshu xueqing wenhan jiaoyan duxue houqin jiaxiao zaochao"

  for agent in $AGENTS; do
    ws="$OC_HOME/workspace-$agent"
    mkdir -p "$ws/skills"

    # 部署 SOUL.md（替换仓库路径占位符）
    if [ -f "$REPO_DIR/agents/$agent/SOUL.md" ]; then
      if [ -f "$ws/SOUL.md" ]; then
        cp "$ws/SOUL.md" "$ws/SOUL.md.bak.$(date +%Y%m%d-%H%M%S)"
      fi
      sed "s|__REPO_DIR__|$REPO_DIR|g" "$REPO_DIR/agents/$agent/SOUL.md" > "$ws/SOUL.md"
    fi

    # 写入工作协议
    cat > "$ws/AGENTS.md" << 'AGENTS_EOF'
# AGENTS.md · 教育版工作协议

1. 接到任务先回复"已接旨"。
2. 输出必须包含：任务ID、结果、关联学生（如有）、后续建议。
3. 需要协作时，回复尚书省请求转派，不跨部直连。
4. 涉及学生隐私的内容必须标注 [隐私] 标记。
5. 涉及具体学生的产出，完成后须通知尚书省转交学情数据部归档。
6. 学生档案协议三条铁律：固定六维、事实/解读分离、矛盾不抹平。
7. SOUL.md 可随时升级，升级后在变更日志中记录。
AGENTS_EOF

    log "  workspace-$agent"
  done
}

# ── Step 3: 注册 Agents 到 openclaw.json ─────────────────────
register_agents() {
  info "注册教育版 Agents..."

  python3 << 'PYEOF'
import json, pathlib, sys

cfg_path = pathlib.Path.home() / '.openclaw' / 'openclaw.json'
cfg = json.loads(cfg_path.read_text())

# 教育版 11 个 Agent 注册表
# identity: 看板显示名+emoji
# subagents.allowAgents: 权限矩阵（谁能调用谁）
AGENTS = [
    {
        "id": "taizi",
        "identity": {"emoji": "👶", "name": "太子·分拣官"},
        "subagents": {"allowAgents": ["zhongshu"]}
    },
    {
        "id": "zhongshu",
        "identity": {"emoji": "📜", "name": "中书省·教学规划院"},
        "subagents": {"allowAgents": ["menxia", "shangshu"]}
    },
    {
        "id": "menxia",
        "identity": {"emoji": "🔍", "name": "门下省·督导处"},
        "subagents": {"allowAgents": ["shangshu", "zhongshu"]}
    },
    {
        "id": "shangshu",
        "identity": {"emoji": "📮", "name": "尚书省·教务调度"},
        "subagents": {"allowAgents": ["zhongshu", "menxia", "xueqing", "wenhan", "jiaoyan", "duxue", "houqin", "jiaxiao"]}
    },
    {
        "id": "xueqing",
        "identity": {"emoji": "📚", "name": "户部·学情数据部"},
        "subagents": {"allowAgents": ["shangshu"]}
    },
    {
        "id": "wenhan",
        "identity": {"emoji": "📝", "name": "礼部·文翰部"},
        "subagents": {"allowAgents": ["shangshu"]}
    },
    {
        "id": "jiaoyan",
        "identity": {"emoji": "⚔️", "name": "兵部·教研部"},
        "subagents": {"allowAgents": ["shangshu"]}
    },
    {
        "id": "duxue",
        "identity": {"emoji": "⚖️", "name": "刑部·督学部"},
        "subagents": {"allowAgents": ["shangshu"]}
    },
    {
        "id": "houqin",
        "identity": {"emoji": "🔧", "name": "工部·后勤资源部"},
        "subagents": {"allowAgents": ["shangshu"]}
    },
    {
        "id": "jiaxiao",
        "identity": {"emoji": "📋", "name": "吏部·家校联络部"},
        "subagents": {"allowAgents": ["shangshu"]}
    },
    {
        "id": "zaochao",
        "identity": {"emoji": "🌅", "name": "早朝官·晨会播报"},
        "subagents": {"allowAgents": []}
    },
]

agents_cfg = cfg.setdefault('agents', {})
agents_list = agents_cfg.get('list', [])
existing_ids = {a['id'] for a in agents_list}

added = 0
updated = 0
for ag in AGENTS:
    ag_id = ag['id']
    ws = str(pathlib.Path.home() / f'.openclaw/workspace-{ag_id}')

    if ag_id in existing_ids:
        # 更新已有 agent 的 workspace/identity/subagents
        for existing in agents_list:
            if existing['id'] == ag_id:
                existing['workspace'] = ws
                existing['identity'] = ag['identity']
                existing['subagents'] = ag['subagents']
                updated += 1
                print(f'  ~ 更新: {ag["identity"]["name"]} ({ag_id})')
                break
    else:
        entry = {
            'id': ag_id,
            'workspace': ws,
            'identity': ag['identity'],
            'subagents': ag['subagents'],
        }
        agents_list.append(entry)
        added += 1
        print(f'  + 注册: {ag["identity"]["name"]} ({ag_id})')

agents_cfg['list'] = agents_list
cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2))
print(f'\n完成: 新注册 {added} 个, 更新 {updated} 个')
PYEOF

  log "Agents 注册完成"
}

# ── Step 4: 初始化数据目录 ─────────────────────────────────────
init_data() {
  info "初始化数据目录..."

  mkdir -p "$REPO_DIR/data/students"
  mkdir -p "$REPO_DIR/data/resources/maps"
  mkdir -p "$REPO_DIR/data/resources/artifacts"
  mkdir -p "$REPO_DIR/data/resources/documents"
  mkdir -p "$REPO_DIR/data/resources/videos"
  mkdir -p "$REPO_DIR/data/resources/timelines"
  mkdir -p "$REPO_DIR/data/resources/templates"

  # 初始化数据文件
  for f in live_status.json agent_config.json model_change_log.json; do
    if [ ! -f "$REPO_DIR/data/$f" ]; then
      echo '{}' > "$REPO_DIR/data/$f"
    fi
  done

  # 示例课表
  if [ ! -f "$REPO_DIR/data/schedule.json" ]; then
    cat > "$REPO_DIR/data/schedule.json" << 'EOF'
{
  "class": "初二(3)班",
  "teacher": "班主任",
  "semester": "2025-2026下",
  "weekly_schedule": {
    "monday":    [{"period": 2, "subject": "历史", "class": "初二3班", "topic": ""}],
    "tuesday":   [{"period": 5, "subject": "历史", "class": "初二1班", "topic": ""}],
    "wednesday": [{"period": 3, "subject": "历史", "class": "初二3班", "topic": ""}, {"period": 7, "subject": "班会", "class": "初二3班", "topic": ""}],
    "thursday":  [{"period": 4, "subject": "历史", "class": "初二2班", "topic": ""}],
    "friday":    [{"period": 1, "subject": "历史", "class": "初二3班", "topic": ""}]
  }
}
EOF
    log "示例课表已创建"
  fi

  log "数据目录初始化完成"
}

# ── Step 5: 配置飞书频道路由到太子 ────────────────────────────
setup_channel_routing() {
  info "配置消息路由..."

  python3 << 'PYEOF'
import json, pathlib

cfg_path = pathlib.Path.home() / '.openclaw' / 'openclaw.json'
cfg = json.loads(cfg_path.read_text())

# 设置频道路由：飞书消息 → 太子（分拣官）
# 用户可以之后在 openclaw.json 中调整
channels = cfg.get('channels', {})
if 'feishu' in channels or 'feishu-openclaw-plugin' in cfg.get('extensions', {}).get('entries', {}):
    # 设置 session dmScope 为 per-channel-peer（已有）
    session = cfg.setdefault('session', {})
    if session.get('dmScope') != 'per-channel-peer':
        session['dmScope'] = 'per-channel-peer'
    print('  飞书频道已检测到，消息将通过太子(taizi)分拣')
    print('  提示：可在 openclaw.json 中设置 channels.feishu.agent = "taizi" 将飞书消息路由到太子')
else:
    print('  未检测到飞书频道配置，跳过路由设置')
    print('  提示：安装后可通过 openclaw wizard 配置消息频道')

cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2))
PYEOF

  log "消息路由配置完成"
}

# ── Step 6: 重启 Gateway ────────────────────────────────────
restart_gateway() {
  info "重启 OpenClaw Gateway 使配置生效..."
  if openclaw gateway restart 2>/dev/null; then
    log "Gateway 已重启"
  else
    warn "Gateway 重启失败（可能未运行），请手动执行: openclaw gateway restart"
  fi
}

# ── Main ─────────────────────────────────────────────────────
banner
check_deps
backup_config
create_workspaces
register_agents
init_data
setup_channel_routing
restart_gateway

echo ""
echo -e "${GREEN}══════════════════════════════════════════════${NC}"
echo -e "${GREEN}  🎉 教育版三省六部安装完成！${NC}"
echo -e "${GREEN}══════════════════════════════════════════════${NC}"
echo ""
echo "  📂 项目目录:     $REPO_DIR"
echo "  📂 Workspace:    $OC_HOME/workspace-{taizi,zhongshu,...}"
echo "  📂 学生档案目录:  $REPO_DIR/data/students/"
echo "  📂 配置备份:      $OC_HOME/backups/"
echo ""
echo "  🏛️ 已注册 11 个 Agent:"
echo "     👶 太子(分拣) → 📜 中书省(规划) → 🔍 门下省(审核)"
echo "     → 📮 尚书省(调度) → 📚📝⚔️⚖️🔧📋 六部(执行)"
echo ""
echo "  💡 下一步:"
echo "     1. 在飞书/Telegram 给太子发消息即可开始"
echo "     2. 或直接在 OpenClaw 终端给特定 Agent 发指令"
echo "     3. 随时在对话中升级 SOUL.md"
echo ""
echo -e "${BLUE}  ⚔️ 以古制御新技，以智慧育桃李${NC}"
echo ""
