#!/usr/bin/env python3
"""从 tasks_source.json 生成 live_status.json（看板读取此文件）"""
import json, pathlib, sys
from datetime import datetime, timezone

REPO = pathlib.Path(__file__).resolve().parent.parent
DATA = REPO / 'data'
sys.path.insert(0, str(REPO / 'scripts'))
from file_lock import atomic_json_read, atomic_json_write

def calc_heartbeat(task):
    updated = task.get('updatedAt', '')
    if not updated:
        return 'unknown'
    try:
        dt = datetime.fromisoformat(updated.replace('Z', '+00:00'))
        age = (datetime.now(timezone.utc) - dt).total_seconds()
        if age < 120:
            return 'active'
        elif age < 600:
            return 'warn'
        else:
            return 'stale'
    except Exception:
        return 'unknown'

def main():
    tasks_path = DATA / 'tasks_source.json'
    tasks = atomic_json_read(str(tasks_path))
    if not isinstance(tasks, list):
        tasks = []

    active = [t for t in tasks if not t.get('archived', False)]
    archived = [t for t in tasks if t.get('archived', False)]

    for t in active:
        t['_heartbeat'] = calc_heartbeat(t)

    metrics = {
        'total': len(active),
        'done': sum(1 for t in active if t.get('state') == 'Done'),
        'doing': sum(1 for t in active if t.get('state') in ('Doing', 'Review')),
        'blocked': sum(1 for t in active if t.get('state') == 'Blocked'),
        'pending': sum(1 for t in active if t.get('state') in ('Inbox', 'Taizi', 'Zhongshu', 'Menxia', 'Assigned')),
    }

    org_stats = {}
    for t in active:
        org = t.get('org', '未分配')
        org_stats.setdefault(org, {'total': 0, 'done': 0, 'doing': 0})
        org_stats[org]['total'] += 1
        if t.get('state') == 'Done':
            org_stats[org]['done'] += 1
        elif t.get('state') in ('Doing', 'Review'):
            org_stats[org]['doing'] += 1

    live = {
        'generatedAt': datetime.now(timezone.utc).isoformat(),
        'tasks': active,
        'history': archived,
        'metrics': metrics,
        'orgStats': org_stats,
    }
    atomic_json_write(str(DATA / 'live_status.json'), live)

if __name__ == '__main__':
    main()
