"""Offline evidence-coverage benchmark; never calls a model or uploads history.

Run from the repository root: .venv/Scripts/python.exe scripts/benchmark_context_recall.py
The scores measure fixture evidence presence, not answer correctness or semantic quality.
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.memory import InMemoryMemoryManager
from core.observation_context import recent_observation_context


def run_benchmark():
    scenes = [
        {'id': 'editor', 'time': '10:00', 'description': 'editor: 修改 observer.py'},
        {'id': 'terminal', 'time': '10:01', 'description': 'terminal: 运行测试失败'},
        {'id': 'browser', 'time': '10:02', 'description': 'browser: 查询异常说明'},
    ]
    questions = [
        ('最新窗口', ['browser']), ('上一个窗口', ['terminal']),
        ('之前修改的文件', ['observer.py']),
        ('从编辑到查阅的顺序', ['editor', 'terminal', 'browser']),
        ('测试后打开什么', ['terminal', 'browser']),
        ('最初与最终场景', ['editor', 'browser']),
    ]
    temporal = []
    for count in (1, 2, 3):
        prompt, _ = recent_observation_context(scenes, limit=count)
        hits = [name for name, evidence in questions if all(token in prompt for token in evidence)]
        temporal.append({'recent_count': count, 'evidence_hits': len(hits),
                         'questions': len(questions), 'prompt_chars': len(prompt), 'covered': hits})

    memory = InMemoryMemoryManager()
    documents = ['The Aurora deployment uses staging.', 'The meeting is on Friday.',
                 '用户偏好：乌龙茶。', '缓存错误发生在Redis服务。']
    for text in documents:
        memory.add_message('assistant', text)
    queries = [('Aurora', 0, 'lexical'), ('Friday', 1, 'lexical'),
               ('乌龙茶', 2, 'lexical'), ('Redis', 3, 'lexical'),
               ('preproduction environment', 0, 'paraphrase'),
               ('When do we gather?', 1, 'paraphrase'),
               ('tea preference', 2, 'paraphrase'), ('内存数据库故障', 3, 'paraphrase')]
    rows = []
    start = time.perf_counter()
    for query, expected, category in queries:
        matches = memory.search_conversation(query, limit=3)
        rows.append({'query': query, 'kind': category,
                     'hit_at_3': any(row['snippet'] == documents[expected] for row in matches),
                     'result_count': len(matches)})
    return {'fixture': 'synthetic-context-recall-v1', 'temporal': temporal,
            'history': {'hits_at_3': sum(row['hit_at_3'] for row in rows),
                        'queries': len(rows), 'rows': rows,
                        'elapsed_ms': round((time.perf_counter() - start) * 1000, 3),
                        'network_requests': 0, 'uploaded_history_chars': 0,
                        'fixture_history_chars': sum(map(len, documents))},
            'decision': 'Keep local lexical recall; hybrid embedding requires an opt-in evaluation.',
            'limitations': ['Evidence presence is not model answer accuracy.',
                            'No embedding provider quality or currency cost was measured.',
                            'Observation text beyond truncation or outside the window is unavailable.']}


if __name__ == '__main__':
    print(json.dumps(run_benchmark(), ensure_ascii=False, indent=2))
