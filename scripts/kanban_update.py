#!/usr/bin/env python3
"""看板 CLI —— Agent 调用此脚本更新任务状态"""
import argparse, json, pathlib, sys, os, subprocess
from datetime import datetime, timezone

REPO = pathlib.Path(__file__).resolve().parent.parent
DATA = REPO / 'data'
TASKS_FILE = DATA / 'tasks_source.json'

sys.path.insert(0, str(REPO / 'scripts'))
from file_lock import atomic_json_read, atomic_json_update


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def load_tasks():
    data = atomic_json_read(str(TASKS_FILE))
    return data if isinstance(data, list) else []


def save_tasks(tasks):
    from file_lock import atomic_json_write
    atomic_json_write(str(TASKS_FILE), tasks)


def find_task(tasks, task_id):
    for t in tasks:
        if t['id'] == task_id:
            return t
    return None


def cmd_create(args):
    tasks = load_tasks()
    if find_task(tasks, args.id):
        print(f'任务 {args.id} 已存在，跳过创建')
        return
    task = {
        'id': args.id,
        'title': args.title,
        'state': args.state or 'Inbox',
        'org': args.org or '',
        'official': args.official or '',
        'now': args.remark or '',
        'priority': 'normal',
        'output': '',
        'block': '无',
        'todos': [],
        'flow_log': [{'at': now_iso(), 'from': '皇上', 'to': args.org or '太子', 'remark': f'下旨：{args.title}'}],
        'progress_log': [],
        'archived': False,
        'createdAt': now_iso(),
        'updatedAt': now_iso(),
    }
    tasks.append(task)
    save_tasks(tasks)
    print(f'✅ 已创建: {args.id} "{args.title}"')
    trigger_refresh()


def cmd_state(args):
    tasks = load_tasks()
    t = find_task(tasks, args.id)
    if not t:
        print(f'❌ 任务 {args.id} 不存在'); return
    t['state'] = args.state
    t['now'] = args.remark or t.get('now', '')
    t['updatedAt'] = now_iso()
    save_tasks(tasks)
    print(f'✅ {args.id} → {args.state}')
    trigger_refresh()


def cmd_flow(args):
    tasks = load_tasks()
    t = find_task(tasks, args.id)
    if not t:
        print(f'❌ 任务 {args.id} 不存在'); return
    t.setdefault('flow_log', []).append({
        'at': now_iso(), 'from': args.src, 'to': args.dst, 'remark': args.remark or ''
    })
    t['updatedAt'] = now_iso()
    save_tasks(tasks)
    print(f'✅ {args.id}: {args.src} → {args.dst}')
    trigger_refresh()


def cmd_done(args):
    tasks = load_tasks()
    t = find_task(tasks, args.id)
    if not t:
        print(f'❌ 任务 {args.id} 不存在'); return
    t['state'] = 'Done'
    t['output'] = args.output or ''
    t['now'] = args.summary or '已完成'
    t['updatedAt'] = now_iso()
    t.setdefault('flow_log', []).append({
        'at': now_iso(), 'from': t.get('org', ''), 'to': '皇上', 'remark': f'✅ 回奏：{args.summary or "完成"}'
    })
    save_tasks(tasks)
    print(f'✅ {args.id} → Done')
    trigger_refresh()


def cmd_progress(args):
    tasks = load_tasks()
    t = find_task(tasks, args.id)
    if not t:
        print(f'❌ 任务 {args.id} 不存在'); return
    entry = {'at': now_iso(), 'agent': '', 'text': args.text}
    if args.todos:
        entry['todos'] = args.todos
    t.setdefault('progress_log', []).append(entry)
    t['now'] = args.text
    t['updatedAt'] = now_iso()
    save_tasks(tasks)
    print(f'✅ {args.id} progress updated')
    trigger_refresh()


def cmd_todo(args):
    tasks = load_tasks()
    t = find_task(tasks, args.id)
    if not t:
        print(f'❌ 任务 {args.id} 不存在'); return
    todos = t.setdefault('todos', [])
    existing = None
    for td in todos:
        if str(td.get('id')) == str(args.todo_id):
            existing = td; break
    if existing:
        existing['title'] = args.title
        existing['status'] = args.status
        if args.detail:
            existing['detail'] = args.detail
    else:
        td = {'id': str(args.todo_id), 'title': args.title, 'status': args.status}
        if args.detail:
            td['detail'] = args.detail
        todos.append(td)
    t['updatedAt'] = now_iso()
    save_tasks(tasks)
    print(f'✅ {args.id} todo#{args.todo_id} → {args.status}')
    trigger_refresh()


def trigger_refresh():
    """异步触发 live_status 刷新"""
    try:
        script = REPO / 'scripts' / 'refresh_live_data.py'
        if script.exists():
            subprocess.Popen([sys.executable, str(script)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


def main():
    parser = argparse.ArgumentParser(description='看板 CLI')
    sub = parser.add_subparsers(dest='cmd')

    p = sub.add_parser('create')
    p.add_argument('id')
    p.add_argument('title')
    p.add_argument('state', nargs='?', default='Inbox')
    p.add_argument('org', nargs='?', default='')
    p.add_argument('official', nargs='?', default='')
    p.add_argument('remark', nargs='?', default='')

    p = sub.add_parser('state')
    p.add_argument('id')
    p.add_argument('state')
    p.add_argument('remark', nargs='?', default='')

    p = sub.add_parser('flow')
    p.add_argument('id')
    p.add_argument('src')
    p.add_argument('dst')
    p.add_argument('remark', nargs='?', default='')

    p = sub.add_parser('done')
    p.add_argument('id')
    p.add_argument('output', nargs='?', default='')
    p.add_argument('summary', nargs='?', default='')

    p = sub.add_parser('progress')
    p.add_argument('id')
    p.add_argument('text')
    p.add_argument('todos', nargs='?', default='')

    p = sub.add_parser('todo')
    p.add_argument('id')
    p.add_argument('todo_id')
    p.add_argument('title')
    p.add_argument('status')
    p.add_argument('--detail', default='')

    args = parser.parse_args()
    if not args.cmd:
        parser.print_help(); return

    {'create': cmd_create, 'state': cmd_state, 'flow': cmd_flow,
     'done': cmd_done, 'progress': cmd_progress, 'todo': cmd_todo}[args.cmd](args)


if __name__ == '__main__':
    main()
