#!/usr/bin/env python3
"""三省六部·教育版 —— 军机处看板 API 服务器
纯 stdlib，零依赖。提供 API + 静态文件服务。
"""
import http.server, json, os, pathlib, sys, urllib.parse, subprocess, shutil
from datetime import datetime, timezone
from functools import partial

PORT = int(os.environ.get('EDICT_PORT', '7891'))
BASE = pathlib.Path(__file__).resolve().parent
REPO = BASE.parent
DATA = REPO / 'data'
SCRIPTS = REPO / 'scripts'
TASKS_FILE = DATA / 'tasks_source.json'
STUDENTS_DIR = DATA / 'students'

sys.path.insert(0, str(SCRIPTS))
from file_lock import atomic_json_read, atomic_json_write, atomic_json_update

# ── Pipeline 定义 ─────────────────────────────────────────────
PIPELINE = ['Inbox','Taizi','Zhongshu','Menxia','Assigned','Doing','Review','Done']
STATE_LABELS = {
    'Inbox':'待分拣','Taizi':'太子分拣中','Zhongshu':'中书省规划中',
    'Menxia':'门下省审议中','Assigned':'已派发','Doing':'执行中',
    'Review':'待审查','Done':'已完成','Blocked':'阻塞','Cancelled':'已取消',
}
ORG_MAP = {
    'Taizi':'太子','Zhongshu':'中书省','Menxia':'门下省','Assigned':'尚书省',
    'Doing':'六部','Review':'尚书省','Done':'完成',
}

# ── 工具函数 ──────────────────────────────────────────────────
def now_iso():
    return datetime.now(timezone.utc).isoformat()

def read_json(path):
    data = atomic_json_read(str(path))
    return data if data is not None else ([] if 'tasks' in str(path) else {})

def json_response(handler, data, code=200):
    body = json.dumps(data, ensure_ascii=False, indent=2).encode('utf-8')
    handler.send_response(code)
    handler.send_header('Content-Type','application/json; charset=utf-8')
    handler.send_header('Content-Length', str(len(body)))
    handler.send_header('Access-Control-Allow-Origin','*')
    handler.end_headers()
    handler.wfile.write(body)

def read_body(handler):
    length = int(handler.headers.get('Content-Length', 0))
    if length == 0:
        return {}
    return json.loads(handler.rfile.read(length))

def find_task(tasks, tid):
    for t in tasks:
        if t['id'] == tid:
            return t
    return None

def trigger_refresh():
    try:
        subprocess.Popen([sys.executable, str(SCRIPTS/'refresh_live_data.py')],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


# ── Agent 调度引擎 ────────────────────────────────────────────
# 状态 → 应该由哪个 Agent 处理
STATE_TO_AGENT = {
    'Taizi':     'taizi',
    'Zhongshu':  'zhongshu',
    'Menxia':    'menxia',
    'Assigned':  'shangshu',
    'Doing':     None,  # 六部由尚书省派发，不在此调度
    'Review':    'shangshu',
}

# 部门名 → Agent ID（直接下旨给六部时使用）
ORG_TO_AGENT = {
    '教研部':     'jiaoyan',
    '学情数据部': 'xueqing',
    '文翰部':     'wenhan',
    '督学部':     'duxue',
    '后勤资源部': 'houqin',
    '家校联络部': 'jiaxiao',
    '中书省':     'zhongshu',
    '门下省':     'menxia',
    '尚书省':     'shangshu',
    '太子':       'taizi',
}

# 调度日志
DISPATCH_LOG = DATA / 'dispatch_log.json'

def dispatch_to_agent(agent_id, message, task_id='', timeout=600):
    """异步调度：通过 openclaw agent CLI 唤醒指定 Agent 并发送消息"""
    import threading

    def _run():
        log_entry = {
            'at': now_iso(),
            'agent': agent_id,
            'task': task_id,
            'message': message[:200],
            'status': 'dispatching',
        }
        try:
            cmd = [
                'openclaw', 'agent',
                '--agent', agent_id,
                '-m', message,
                '--json',
                '--timeout', str(timeout),
            ]
            print(f'📮 调度 → {agent_id}: {message[:80]}...')
            result = subprocess.run(
                cmd, capture_output=True, text=True, timeout=timeout + 30
            )
            if result.returncode == 0:
                log_entry['status'] = 'ok'
                try:
                    resp = json.loads(result.stdout)
                    reply_text = ''
                    for p in resp.get('result', {}).get('payloads', []):
                        if p.get('text'):
                            reply_text += p['text'] + '\n'
                    log_entry['reply'] = reply_text[:500]
                    print(f'✅ {agent_id} 回复: {reply_text[:100]}...')

                    # Agent 执行完后，更新任务状态
                    _post_dispatch_update(task_id, agent_id, reply_text)
                except json.JSONDecodeError:
                    log_entry['reply'] = result.stdout[:500]
            else:
                log_entry['status'] = 'error'
                log_entry['error'] = result.stderr[:300]
                print(f'❌ {agent_id} 调度失败: {result.stderr[:100]}')
        except subprocess.TimeoutExpired:
            log_entry['status'] = 'timeout'
            print(f'⏰ {agent_id} 调度超时')
        except Exception as e:
            log_entry['status'] = 'exception'
            log_entry['error'] = str(e)[:200]
            print(f'❌ {agent_id} 调度异常: {e}')

        # 写入调度日志
        try:
            logs = atomic_json_read(str(DISPATCH_LOG))
            if not isinstance(logs, list):
                logs = []
            logs.append(log_entry)
            # 只保留最近 100 条
            if len(logs) > 100:
                logs = logs[-100:]
            atomic_json_write(str(DISPATCH_LOG), logs)
        except Exception:
            pass

    t = threading.Thread(target=_run, daemon=True)
    t.start()
    return True


def _post_dispatch_update(task_id, agent_id, reply_text):
    """Agent 执行完成后，自动推进 pipeline 并调度下一个 Agent"""
    if not task_id:
        return

    # Pipeline 自动推进规则：当前状态 → 完成后推进到
    ADVANCE_RULES = {
        'Zhongshu': ('Menxia', '中书省规划完成，提交门下省审议', '中书省', '门下省'),
        'Assigned': ('Doing',  '尚书省已派发，六部开始执行', '尚书省', None),
        'Doing':    ('Review', '六部执行完成，提交审查', None, '尚书省'),
        'Review':   ('Done',   '审查通过，任务完成', '尚书省', '皇上'),
    }

    try:
        tasks = read_json(TASKS_FILE)
        if not isinstance(tasks, list):
            return
        t = find_task(tasks, task_id)
        if not t:
            return

        cur_state = t.get('state', '')

        # 记录 Agent 回复到 progress_log
        t.setdefault('progress_log', []).append({
            'at': now_iso(),
            'agent': agent_id,
            'text': f'[Agent 回复] {reply_text[:3000]}',
        })

        # 自动推进状态
        rule = ADVANCE_RULES.get(cur_state)
        if rule:
            next_state, now_text, from_who, to_who = rule
            t['state'] = next_state
            t['now'] = now_text
            if from_who and to_who:
                t.setdefault('flow_log', []).append({
                    'at': now_iso(),
                    'from': from_who,
                    'to': to_who,
                    'remark': f'{"📋" if next_state != "Done" else "✅"} {now_text}',
                })

        t['updatedAt'] = now_iso()
        atomic_json_write(str(TASKS_FILE), tasks)
        trigger_refresh()

        # 推进后，调度下一个 Agent
        if rule:
            dispatch_for_state(t)

    except Exception as e:
        print(f'⚠️ _post_dispatch_update 异常: {e}')


def dispatch_for_state(task, prev_state=None):
    """根据任务当前状态，调度对应的 Agent"""
    state = task.get('state', '')
    tid = task.get('id', '')
    title = task.get('title', '')
    org = task.get('org', '')

    # 1. 根据 pipeline 状态调度
    agent_id = STATE_TO_AGENT.get(state)

    # 2. 如果是 Doing 状态且有明确的 org，调度对应六部
    if state == 'Doing' and org:
        agent_id = ORG_TO_AGENT.get(org)

    if not agent_id:
        print(f'⚠️ 无法确定 {tid} 状态 {state} 的调度目标')
        return False

    # 构造消息
    if state == 'Zhongshu':
        msg = f'''📋 太子·旨意传达
任务ID: {tid}
旨意内容: {title}
请接旨并起草执行方案，提交门下省审议后转尚书省执行。'''
    elif state == 'Menxia':
        msg = f'''📋 中书省·方案提交审议
任务ID: {tid}
旨意: {title}
请审议方案，给出准奏或封驳结论。'''
    elif state == 'Assigned':
        msg = f'''📋 门下省准奏·转尚书省派发
任务ID: {tid}
旨意: {title}
请派发任务给相关部门执行。'''
    elif state == 'Doing':
        msg = f'''📮 尚书省·任务令
任务ID: {tid}
任务: {title}
请执行并汇报成果。'''
    else:
        msg = f'''任务ID: {tid}\n内容: {title}\n当前状态: {STATE_LABELS.get(state, state)}'''

    dispatch_to_agent(agent_id, msg, task_id=tid)
    return True


# ── HTTP Handler ──────────────────────────────────────────────
class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        # 静默常规请求日志
        pass

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin','*')
        self.send_header('Access-Control-Allow-Methods','GET,POST,OPTIONS')
        self.send_header('Access-Control-Allow-Headers','Content-Type')
        self.end_headers()

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path

        # ── API ──
        if path == '/api/live-status':
            data = read_json(DATA/'live_status.json')
            if not data or not data.get('tasks'):
                # 如果 live_status 不存在，直接从 tasks_source 生成
                trigger_refresh()
                import time; time.sleep(0.3)
                data = read_json(DATA/'live_status.json')
            return json_response(self, data or {'tasks':[],'history':[],'metrics':{}})

        if path == '/api/tasks':
            tasks = read_json(TASKS_FILE)
            if not isinstance(tasks, list): tasks = []
            return json_response(self, tasks)

        if path == '/api/pipeline':
            return json_response(self, {
                'stages': PIPELINE,
                'labels': STATE_LABELS,
                'orgMap': ORG_MAP,
            })

        if path == '/api/schedule':
            return json_response(self, read_json(DATA/'schedule.json'))

        if path.startswith('/api/student/'):
            name = urllib.parse.unquote(path.split('/api/student/')[-1])
            # 搜索学生档案
            for f in STUDENTS_DIR.glob('*.json'):
                if f.name == 'EXAMPLE.json': continue
                s = atomic_json_read(str(f))
                if s and s.get('name') == name:
                    return json_response(self, s)
            return json_response(self, {'error': f'未找到学生: {name}'}, 404)

        if path == '/api/students':
            students = []
            if STUDENTS_DIR.exists():
                for f in sorted(STUDENTS_DIR.glob('*.json')):
                    if f.name == 'EXAMPLE.json': continue
                    s = atomic_json_read(str(f))
                    if s:
                        students.append({
                            'id': s.get('id',''),
                            'name': s.get('name',''),
                            'class': s.get('class',''),
                            'trend': s.get('dimensions',{}).get('recent_trend',{}).get('direction',''),
                            'warning': s.get('dimensions',{}).get('recent_trend',{}).get('warning_level','none'),
                            'contradictions': len(s.get('contradictions',[])),
                        })
            return json_response(self, students)

        if path.startswith('/api/task-detail/'):
            tid = path.split('/')[-1]
            tasks = read_json(TASKS_FILE)
            if not isinstance(tasks, list): tasks = []
            t = find_task(tasks, tid)
            if t: return json_response(self, t)
            return json_response(self, {'error':'not found'}, 404)

        if path == '/api/agents-status':
            agents = []
            oc_cfg = read_json(pathlib.Path.home()/'.openclaw'/'openclaw.json')
            # Load dispatch log for token/activity stats
            dispatch_logs = read_json(DISPATCH_LOG)
            if not isinstance(dispatch_logs, list): dispatch_logs = []
            # Aggregate stats per agent
            agent_stats = {}
            for log in dispatch_logs:
                aid = log.get('agent', '')
                if aid not in agent_stats:
                    agent_stats[aid] = {'calls': 0, 'ok': 0, 'errors': 0, 'last_at': ''}
                agent_stats[aid]['calls'] += 1
                if log.get('status') == 'ok': agent_stats[aid]['ok'] += 1
                elif log.get('status') in ('error', 'timeout'): agent_stats[aid]['errors'] += 1
                if log.get('at', '') > agent_stats[aid]['last_at']:
                    agent_stats[aid]['last_at'] = log.get('at', '')
            for a in oc_cfg.get('agents', {}).get('list', []):
                aid = a.get('id')
                stats = agent_stats.get(aid, {})
                agents.append({
                    'id': aid,
                    'name': a.get('identity', {}).get('name', aid),
                    'emoji': a.get('identity', {}).get('emoji', ''),
                    'model': a.get('model', {}).get('id', ''),
                    'subagents': a.get('subagents', {}).get('allowAgents', []),
                    'calls': stats.get('calls', 0),
                    'ok': stats.get('ok', 0),
                    'errors': stats.get('errors', 0),
                    'last_at': stats.get('last_at', ''),
                })
            return json_response(self, agents)

        if path == '/api/agent-config':
            oc_cfg = read_json(pathlib.Path.home()/'.openclaw'/'openclaw.json')
            agents = oc_cfg.get('agents', {}).get('list', [])
            result = []
            for a in agents:
                result.append({
                    'id': a.get('id'),
                    'name': a.get('identity', {}).get('name', a.get('id')),
                    'emoji': a.get('identity', {}).get('emoji', ''),
                    'model': a.get('model', {}).get('id', ''),
                    'provider': a.get('model', {}).get('provider', ''),
                })
            return json_response(self, result)

        if path == '/api/dispatch-log':
            logs = read_json(DISPATCH_LOG)
            if not isinstance(logs, list): logs = []
            return json_response(self, list(reversed(logs[-50:])))  # latest 50, newest first

        if path == '/healthz':
            return json_response(self, {'status':'ok','time':now_iso()})

        # ── 静态文件 ──
        return self.serve_static(path)

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path

        if path == '/api/create-task':
            body = read_body(self)
            title = body.get('title','').strip()
            if not title:
                return json_response(self, {'error':'title required'}, 400)
            tasks = read_json(TASKS_FILE)
            if not isinstance(tasks, list): tasks = []
            # 生成 ID
            today = datetime.now().strftime('%Y%m%d')
            existing = [t['id'] for t in tasks if t['id'].startswith(f'JJC-{today}-')]
            seq = len(existing) + 1
            tid = f'JJC-{today}-{seq:03d}'
            org = body.get('org', '中书省')
            task = {
                'id': tid, 'title': title, 'state': body.get('state','Zhongshu'),
                'org': org, 'official': body.get('official',''),
                'now': body.get('remark', f'已下旨给{org}'),
                'priority': body.get('priority','normal'),
                'output': '', 'block': '无', 'todos': [],
                'flow_log': [{'at':now_iso(),'from':'皇上','to':org,'remark':f'下旨：{title}'}],
                'progress_log': [], 'archived': False,
                'createdAt': now_iso(), 'updatedAt': now_iso(),
            }
            tasks.append(task)
            atomic_json_write(str(TASKS_FILE), tasks)
            trigger_refresh()
            # 🚀 调度 Agent 执行
            dispatch_for_state(task)
            return json_response(self, {'ok': True, 'id': tid, 'task': task})

        if path == '/api/task-action':
            body = read_body(self)
            tid = body.get('id')
            action = body.get('action')  # stop / cancel / resume / archive
            tasks = read_json(TASKS_FILE)
            if not isinstance(tasks, list): tasks = []
            t = find_task(tasks, tid)
            if not t:
                return json_response(self, {'error':'not found'}, 404)
            if action == 'stop':
                t['state'] = 'Blocked'
                t['now'] = '已叫停'
            elif action == 'cancel':
                t['state'] = 'Cancelled'
                t['now'] = '已取消'
            elif action == 'resume':
                t['state'] = body.get('resumeState', 'Doing')
                t['now'] = '已恢复'
            elif action == 'close':
                t['state'] = 'Done'
                t['archived'] = True
                t['now'] = '已关闭'
                t.setdefault('flow_log', []).append({
                    'at': now_iso(), 'from': '皇上', 'to': '完成',
                    'remark': '🔒 手动关闭旨意',
                })
            elif action == 'archive':
                t['archived'] = not t.get('archived', False)
            t['updatedAt'] = now_iso()
            atomic_json_write(str(TASKS_FILE), tasks)
            trigger_refresh()
            # 🚀 恢复时调度 Agent
            if action == 'resume':
                dispatch_for_state(t)
            return json_response(self, {'ok': True})

        if path == '/api/review-action':
            body = read_body(self)
            tid = body.get('id')
            action = body.get('action')  # approve / reject
            tasks = read_json(TASKS_FILE)
            if not isinstance(tasks, list): tasks = []
            t = find_task(tasks, tid)
            if not t:
                return json_response(self, {'error':'not found'}, 404)
            if action == 'approve':
                t['state'] = 'Assigned'
                t['now'] = '门下省准奏，转尚书省派发'
                t.setdefault('flow_log',[]).append({'at':now_iso(),'from':'门下省','to':'尚书省','remark':'✅ 准奏'})
            elif action == 'reject':
                t['state'] = 'Zhongshu'
                t['now'] = '门下省封驳，退回中书省'
                t.setdefault('flow_log',[]).append({'at':now_iso(),'from':'门下省','to':'中书省','remark':f'❌ 封驳：{body.get("reason","")}'})
            t['updatedAt'] = now_iso()
            atomic_json_write(str(TASKS_FILE), tasks)
            trigger_refresh()
            # 🚀 准奏→调度尚书省派发，封驳→退回中书省重新规划
            dispatch_for_state(t)
            return json_response(self, {'ok': True})

        if path == '/api/save-student':
            body = read_body(self)
            sid = body.get('id')
            if not sid:
                return json_response(self, {'error':'id required'}, 400)
            STUDENTS_DIR.mkdir(parents=True, exist_ok=True)
            atomic_json_write(str(STUDENTS_DIR/f'{sid}.json'), body)
            return json_response(self, {'ok': True})

        if path == '/api/update-agent-model':
            body = read_body(self)
            agent_id = body.get('agentId')
            model_id = body.get('modelId', '').strip()
            if not agent_id or not model_id:
                return json_response(self, {'error': 'agentId and modelId required'}, 400)
            oc_path = pathlib.Path.home() / '.openclaw' / 'openclaw.json'
            oc_cfg = read_json(oc_path)
            if not oc_cfg:
                return json_response(self, {'error': 'openclaw.json not found'}, 500)
            updated = False
            for a in oc_cfg.get('agents', {}).get('list', []):
                if a.get('id') == agent_id:
                    if 'model' not in a: a['model'] = {}
                    a['model']['id'] = model_id
                    updated = True
                    break
            if not updated:
                return json_response(self, {'error': f'agent {agent_id} not found'}, 404)
            atomic_json_write(str(oc_path), oc_cfg)
            # Log the change
            log_path = DATA / 'model_change_log.json'
            logs = read_json(log_path)
            if not isinstance(logs, list): logs = []
            logs.append({'at': now_iso(), 'agent': agent_id, 'model': model_id})
            atomic_json_write(str(log_path), logs)
            return json_response(self, {'ok': True, 'agent': agent_id, 'model': model_id})

        return json_response(self, {'error':'unknown endpoint'}, 404)

    def serve_static(self, path):
        if path in ('/', '/dashboard', '/dashboard.html', '/index.html'):
            path = '/dashboard.html'
        file_path = BASE / path.lstrip('/')
        if not file_path.exists():
            file_path = BASE / 'dashboard.html'  # SPA fallback
        if not file_path.exists():
            self.send_response(404)
            self.end_headers()
            self.wfile.write(b'Not Found')
            return

        ext = file_path.suffix.lower()
        mime = {
            '.html':'text/html','.css':'text/css','.js':'application/javascript',
            '.json':'application/json','.png':'image/png','.jpg':'image/jpeg',
            '.svg':'image/svg+xml','.ico':'image/x-icon','.woff2':'font/woff2',
        }.get(ext, 'application/octet-stream')

        content = file_path.read_bytes()
        self.send_response(200)
        self.send_header('Content-Type', f'{mime}; charset=utf-8' if mime.startswith('text') else mime)
        self.send_header('Content-Length', str(len(content)))
        self.send_header('Access-Control-Allow-Origin','*')
        self.end_headers()
        self.wfile.write(content)


def main():
    # 确保数据目录和初始文件
    DATA.mkdir(parents=True, exist_ok=True)
    if not TASKS_FILE.exists():
        atomic_json_write(str(TASKS_FILE), [])
    # 首次生成 live_status
    trigger_refresh()

    server = http.server.HTTPServer(('0.0.0.0', PORT), Handler)
    print(f'''
╔══════════════════════════════════════════════╗
║  🏛️  三省六部 · 教育版 · 军机处看板           ║
╚══════════════════════════════════════════════╝
  🌐 http://localhost:{PORT}
  📂 数据目录: {DATA}
  ⏹️  Ctrl+C 停止
''')
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print('\n👋 看板服务已停止')
        server.server_close()

if __name__ == '__main__':
    main()
