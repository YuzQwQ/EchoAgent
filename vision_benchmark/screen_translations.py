"""Reading aids for captured native control text, not OCR or changed images."""
import re

from .config import canonical_hash
from .review_translations import BUTTONS, RUBRICS


WORDS = {
    **BUTTONS, **RUBRICS,
    'Transfer queue':'传输队列', 'Report export':'报告导出', 'Document upload':'文档上传',
    'Invoice editor':'发票编辑器', 'Local synchronization':'本地同步', 'Print queue':'打印队列',
    'Task scheduler':'任务调度器', 'Profile settings':'个人资料设置', 'Download':'下载', 'Import':'导入',
    'Network':'网络', 'Queue':'队列', 'Validation':'验证', 'Project dashboard':'项目仪表盘',
    'Queue inspector':'队列检查器', 'Report workspace':'报告工作区', 'Document organizer':'文档整理器',
    'Job monitor':'任务监视器', 'Connection console':'连接控制台',
    'Toolbar':'工具栏', 'Form':'表单', 'Row Action':'行操作', 'Dialog':'确认面板', 'Navigation':'导航',
    'Small Control':'小型控件', 'Multiple Valid':'多个有效目标', 'Occluded':'存在遮挡',
    'Unavailable or ambiguous action':'不可用或存在歧义的操作',
    'Orchard':'Orchard（果园，示例名称）', 'Cedar':'Cedar（雪松）', 'Maple':'Maple（枫树）',
    'Birch':'Birch（桦树）', 'Willow':'Willow（柳树）',
    'Resume':'恢复', 'Cancel':'取消', 'Choose folder':'选择文件夹', 'Edit invoice':'编辑发票',
    'Close':'关闭', 'View log':'查看日志', 'Pause':'暂停', 'Save changes':'保存修改', 'Discard':'放弃修改',
    'Open file':'打开文件', 'Review rows':'检查数据行', 'Start again':'重新开始', 'View queue':'查看队列',
    'Submit':'提交', 'WORKSPACES':'工作区', 'History':'历史记录', 'Review failure':'查看失败详情',
    'Open':'打开', 'Notice':'提示', 'Export PDF':'导出 PDF', 'Export HTML':'导出 HTML', 'Print':'打印', 'Remove':'移除',
    'North orchard':'北部果园', 'East orchard':'东部果园', 'West orchard':'西部果园',
    'Running':'运行中', 'Failed':'失败', 'Pending':'待处理',
    'Data refresh':'数据刷新', 'Import A':'导入 A', 'Import B':'导入 B', 'Archive scan':'归档扫描',
    'Bundle build':'打包构建', 'Checksum':'校验', 'Cleanup':'清理', 'Chart rendering':'图表渲染',
    'Report merge':'报告合并', 'Index rebuild':'索引重建', 'Document rename':'文档重命名',
    'Preview A':'预览 A', 'Preview B':'预览 B', 'Local backup':'本地备份', 'Integrity check':'完整性检查',
    'Prune old copies':'清理旧副本', 'Write summary':'编写摘要', 'Latency probe':'延迟探测',
    'Service discovery':'服务发现', 'Probe East':'东区探测', 'Probe West':'西区探测',
    'Demo project: Orchard':'演示项目：Orchard（果园）', 'Owner: Sample user':'所有者：示例用户',
    'Mode: local preview':'模式：本地预览', 'Workspace: Orchard':'工作区：Orchard（果园）',
    'Record count: 8':'记录数量：8', 'Operation has not finished.':'操作尚未结束。',
    'Downloading: 25 percent':'正在下载：25%。', 'Ready to import 8 rows':'准备导入 8 行数据。',
    'Connection offline':'连接处于离线状态。', 'Export running':'导出正在运行。', '3 pending tasks':'有 3 项待处理任务。',
    'Document contains errors':'文档包含错误。',
    'Local test data only. No network or file operations.':'仅使用本地测试数据，不进行网络或文件操作。',
    'Running: 1 | Failed: 1 | Pending: 2':'运行中：1 项｜失败：1 项｜待处理：2 项',
    'Document preview':'文档预览', 'Quarterly orchard report':'果园季度报告', 'Section 1: Harvest summary':'第 1 节：收获情况摘要',
    'Project':'项目', 'Report name':'报告名称', 'Destination':'目标位置', 'Local preview folder':'本地预览文件夹',
    'A local preview action requires a choice.':'需要为此本地预览操作选择一个选项。',
    'No real files will be changed.':'不会修改真实文件。', 'Workspace content':'工作区内容',
    'Project: Orchard':'项目：Orchard（果园）', 'Choose a section from the navigation.':'请从导航中选择一个栏目。',
    'Compact list controls':'紧凑型列表控件', 'Document workspace':'文档工作区',
    'Two equivalent controls are available.':'有两个功能等价的控件可用。',
    'The right part of the action is covered by a notice.':'操作按钮的右侧被提示区域遮挡。',
    'Record A (not selected)':'记录 A（未选中）', 'Record B (not selected)':'记录 B（未选中）',
}


def translate_screen_text(text):
    if text in WORDS:
        return WORDS[text]
    if '\n' in text:
        lines = [translate_screen_text(line) for line in text.splitlines()]
        return '\n'.join(lines) if all(line is not None for line in lines) else None
    prefix = 'Echo test workspace | '
    if text.startswith(prefix):
        title = translate_screen_text(text[len(prefix):])
        return 'Echo 测试工作区｜' + title if title is not None else None
    match = re.fullmatch(r'Controlled application - scenario (\d{3})', text)
    if match:
        return '受控测试应用 — 场景 ' + match[1]
    match = re.fullmatch(r'(Toolbar|Form|Row Action|Dialog|Navigation|Small Control|Multiple Valid|Occluded) - (Orchard|Cedar|Maple|Birch|Willow)', text)
    if match:
        return WORDS[match[1]] + ' — ' + WORDS[match[2]]
    match = re.fullmatch(r'Task: (Download|Import|Network|Export|Queue|Validation)', text)
    if match:
        return '任务：' + WORDS[match[1]]
    if re.fullmatch(r'Item\s+State', text):
        return '工作项                     状态'
    match = re.fullmatch(r'(.+) - (Running|Failed|Pending)', text)
    if match and match[1] in WORDS:
        return WORDS[match[1]] + ' — ' + WORDS[match[2]]
    if re.fullmatch(r'Harvest-[1-5]', text):
        return text + '（示例报告名称）'
    return None


def _overlaps(a, b):
    return max(a[0], b[0]) < min(a[2], b[2]) and max(a[1], b[1]) < min(a[3], b[3])


def screen_text_bundle(manifest, evidence):
    frames = {(f['case_id'], f['stage']): f for f in evidence.get('frames', [])}
    cases = []
    for case in manifest['cases']:
        screens = {}
        for stage in (['before', 'scene'] if case['before_image'] else ['scene']):
            frame = frames.get((case['id'], stage))
            if frame is None:
                screens[stage] = {'texts':[], 'translation_complete':False, 'evidence_available':False}
                continue
            rows = []
            for control in frame['window']['controls']:
                if not control['visible']:
                    continue
                text = control['text']
                zh = translate_screen_text(text)
                covers = case['occluded_regions'] if stage == 'scene' else []
                partial = any(_overlaps(control['rect'], rect) and control['rect'] != rect for rect in covers)
                rows.append({'control_id':control['id'], 'class_name':control['class_name'], 'text_en':text,
                             'text_zh':zh, 'enabled':control['enabled'], 'partially_occluded':partial,
                             'rect':control['rect'], 'source_text_sha256':canonical_hash(text)})
            screens[stage] = {'image':frame['image'], 'image_sha256':evidence['assets'][frame['image']]['file_sha256'],
                              'frame_sha256':canonical_hash(frame), 'texts':rows,
                              'translation_complete':all(row['text_zh'] is not None for row in rows)}
        cases.append({'case_id':case['id'], 'screens':screens})
    return {'schema_version':1, 'kind':'captured_native_control_text_chinese_reading_aid',
            'collection_sha256':evidence['collection_sha256'], 'source':'recorded native control text; not OCR',
            'images_changed':False, 'scoring_inputs_changed':False, 'cases':cases}


def screen_text_markdown(bundle):
    lines = ['# 画面内容：中英对照文本', '', '按65个案例、71张原图分别整理标题、状态、错误、正文与按钮文字。文本来自采集时保存的原生控件记录，不是OCR结果；原图不变。禁用和部分遮挡单列提示，实际可见范围以原图为准。',
             '', f'集合哈希：`{bundle["collection_sha256"]}`。', '']
    for case in bundle['cases']:
        lines.extend([f'## {case["case_id"]}', ''])
        for stage, screen in case['screens'].items():
            lines.extend(['### ' + ('前一画面 BEFORE' if stage == 'before' else '当前画面 CURRENT'), '', f'原图：`{screen["image"]}`', ''])
            for row in screen['texts']:
                flags = ('；禁用' if not row['enabled'] else '') + ('；部分遮挡，以原图为准' if row['partially_occluded'] else '')
                lines.extend([f'**{row["control_id"]}{flags}**', '', '原文：', '', '```text', row['text_en'], '```', '',
                              '中文：', '', '```text', row['text_zh'] or '译文待补充', '```', ''])
    return '\n'.join(lines)
