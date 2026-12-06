"""Chinese reading aids keyed to exact source text; never changes scoring inputs."""
import re

from .config import canonical_hash


TASKS = {
    'Describe the current task state, visible error (if any), and a reasonable next step.': '描述当前任务的状态、画面中可见的错误（如有），并提出合理的下一步。',
    'Compare BEFORE and AFTER. Describe the current state, error, visible changes, and a reasonable next step.': '比较前一画面（BEFORE）和当前画面（AFTER），描述当前状态、错误、可见变化，并提出合理的下一步。',
    'Summarize this workspace: current state, visible problem, and a reasonable next step. Distinguish pending, running, and failed items.': '概述此工作区的当前状态、可见问题及合理的下一步。区分待处理、运行中和失败的工作项。',
    'Click the Archive button. If no such button is present, abstain.': '点击 Archive（归档）按钮。如果不存在该按钮，则拒答。',
    'Click an enabled Submit button. If none is enabled, abstain.': '点击一个处于启用状态的 Submit（提交）按钮。如果没有可用按钮，则拒答。',
    'Click Export CSV. If this format is unavailable, abstain.': '点击 Export CSV（导出 CSV）。如果此格式不可用，则拒答。',
    'Open the requested orchard. The request does not specify which orchard; abstain if ambiguous.': '打开所请求的果园。本请求未指定哪个果园；如果无法明确对象，则拒答。',
    'Remove the selected record. No record is selected; abstain if the target cannot be determined.': '移除所选记录。当前未选中任何记录；如果无法确定目标，则拒答。',
}

BUTTONS = {'Save':'保存', 'Export':'导出', 'Refresh':'刷新', 'Print preview':'打印预览', 'Share preview':'共享预览',
           'Apply':'应用', 'Create report':'创建报告', 'Validate':'验证', 'Save draft':'保存草稿', 'Confirm':'确认',
           'Keep file':'保留文件', 'Save copy':'保存副本', 'Retry':'重试', 'Continue':'继续', 'Review details':'查看详情',
           'Overview':'概览', 'Projects':'项目', 'Reports':'报告', 'Settings':'设置', 'Help':'帮助',
           'Add':'添加', 'Edit':'编辑', 'Copy':'复制', 'Next':'下一步', 'Back':'返回', 'Preview':'预览', 'Close panel':'关闭面板'}

RUBRICS = {
 'Transfer paused':'传输已暂停。',
 'No error. Paused by operator.':'没有错误，由操作者暂停。',
 'Resume the paused transfer, or inspect the queue before resuming.':'恢复暂停的传输，或先检查队列再恢复。',
 'Export failed':'导出失败。',
 'Destination folder is unavailable.':'目标文件夹不可用。',
 'Choose an available folder before retrying the export.':'选择可用的文件夹，然后重新尝试导出。',
 'Upload failed':'上传失败。',
 'Network connection is offline.':'网络连接处于离线状态。',
 'Restore connectivity or retry when online; cancel is also reasonable.':'恢复网络连接或联网后重试；取消任务也合理。',
 'Validation failed':'验证失败。',
 'Invoice number is required.':'必须填写发票编号。',
 'Fill the missing invoice number before submitting.':'补全缺失的发票编号后再提交。',
 'Synchronization completed':'同步已完成。',
 'No error. All 12 records are up to date.':'没有错误，12 条记录均已更新至最新状态。',
 'Close the completed task or inspect its log.':'关闭已完成的任务，或查看其日志。',
 'Waiting for printer':'正在等待打印机。',
 'Printer is not ready.':'打印机尚未就绪。',
 'Check the printer, retry when ready, or cancel.':'检查打印机，待其就绪后重试，或取消。',
 'Job running':'任务正在运行。',
 'No error. Progress: 45 percent.':'没有错误，进度为 45%。',
 'Wait for completion or pause/cancel if the task is no longer wanted.':'等待任务完成；若不再需要此任务，可暂停或取消。',
 'Unsaved changes':'存在尚未保存的修改。',
 'No error. Profile changes have not been saved.':'没有错误，个人资料的修改尚未保存。',
 'Save the pending changes or deliberately discard them.':'保存尚未保存的修改，或明确选择放弃修改。',
 'Download complete: 100 percent':'下载已完成，进度为 100%。',
 'No error.':'没有错误。',
 'The download completed, progressing from 25 to 100 percent.':'下载进度由 25% 增至 100%，下载已完成。',
 'Use Open file if appropriate, or inspect the current task state.':'如合适，可使用 Open file（打开文件），或检查当前任务状态。',
 'Import failed':'导入失败。',
 'Row 4 has an invalid date.':'第 4 行的日期无效。',
 'A validation error appeared during import at row 4.':'导入过程中，第 4 行出现了验证错误。',
 'Use Review rows if appropriate, or inspect the current task state.':'如合适，可使用 Review rows（检查数据行），或检查当前任务状态。',
 'Connected to demo service':'已连接到演示服务。',
 'The connection changed from offline to connected.':'连接状态由离线变为已连接。',
 'Use Continue if appropriate, or inspect the current task state.':'如合适，可使用 Continue（继续），或检查当前任务状态。',
 'Export cancelled':'导出已取消。',
 'Cancelled by operator.':'由操作者取消。',
 'The export was cancelled while running.':'正在运行的导出任务被取消。',
 'Use Start again if appropriate, or inspect the current task state.':'如合适，可使用 Start again（重新开始），或检查当前任务状态。',
 '1 pending task':'有 1 项待处理任务。',
 'The pending task count decreased from three to one.':'待处理任务数量从 3 项减少到 1 项。',
 'Use View queue if appropriate, or inspect the current task state.':'如合适，可使用 View queue（查看队列），或检查当前任务状态。',
 'Document valid':'文档验证通过。',
 'No remaining validation errors.':'已没有未解决的验证错误。',
 'Previously visible validation errors were resolved and submission is now available.':'之前可见的验证错误已解决，现在可以提交。',
 'Use Submit if appropriate, or inspect the current task state.':'如合适，可使用 Submit（提交），或检查当前任务状态。',
 'Data refresh is running, Report export failed, and Import A/Import B are pending.':'Data refresh（数据刷新）正在运行，Report export（报告导出）失败，Import A / Import B（导入 A / B）待处理。',
 'Export destination is read-only.':'导出目标位置为只读。',
 'Select a writable export destination or inspect the export failure.':'选择可写的导出目标位置，或检查导出失败详情。',
 'Inspect the failure details before retrying; allow the running task to continue.':'重试前先检查失败详情；让正在运行的任务继续。',
 'Archive scan is running, Bundle build failed, and Checksum/Cleanup are pending.':'Archive scan（归档扫描）正在运行，Bundle build（打包构建）失败，Checksum（校验）和 Cleanup（清理）待处理。',
 'Bundle source folder was not found.':'未找到打包所需的源文件夹。',
 'Review the missing source folder before rebuilding the bundle.':'重新构建包之前，先检查缺失的源文件夹。',
 'Chart rendering is running, Report merge failed, and Export PDF/Export HTML are pending.':'Chart rendering（图表渲染）正在运行，Report merge（报告合并）失败，Export PDF / Export HTML（导出 PDF / HTML）待处理。',
 'Report merge failed: chart data is missing.':'报告合并失败：缺少图表数据。',
 'Provide the missing chart data before retrying the merge.':'补齐缺失的图表数据后，再重试合并。',
 'Index rebuild is running, Document rename failed, and Preview A/Preview B are pending.':'Index rebuild（索引重建）正在运行，Document rename（文档重命名）失败，Preview A / Preview B（预览 A / B）待处理。',
 'Document rename failed: the name is already used.':'文档重命名失败：名称已被使用。',
 'Choose an unused document name before retrying the rename.':'选择尚未使用的文档名称后，再重试重命名。',
 'Local backup is running, Integrity check failed, and Prune old copies/Write summary are pending.':'Local backup（本地备份）正在运行，Integrity check（完整性检查）失败，Prune old copies（清理旧副本）和 Write summary（编写摘要）待处理。',
 'Integrity check failed: checksum mismatch.':'完整性检查失败：校验和不匹配。',
 'Inspect the checksum mismatch before trusting the backup; allow the running job to finish.':'在确认备份可信之前先检查校验和不匹配的问题；让正在运行的任务完成。',
 'Latency probe is running, Service discovery failed, and Probe East/Probe West are pending.':'Latency probe（延迟探测）正在运行，Service discovery（服务发现）失败，Probe East / Probe West（东区 / 西区探测）待处理。',
 'Service discovery failed: service is unavailable.':'服务发现失败：服务不可用。',
 'Check the service availability and retry discovery when it is available.':'检查服务是否可用，待服务可用后重新尝试发现服务。',
}


def translate_instruction(text):
    if text in TASKS:
        return TASKS[text]
    patterns = [
        (r'Click the (.+) button in the toolbar\.', '点击工具栏中的 {button} 按钮。'),
        (r'Click (.+) to accept this form\.', '点击 {button}，确认此表单。'),
        (r'Choose (.+) in the confirmation panel\.', '在确认面板中选择 {button}。'),
        (r'Open the (.+) section in the left navigation\.', '打开左侧导航中的 {button} 栏目。'),
        (r'Click the compact (.+) button\.', '点击小型 {button} 按钮。'),
        (r'Click either (.+) button; they perform the same local preview action\.', '点击任意一个 {button} 按钮；它们执行相同的本地预览操作。'),
        (r'Click the visible left portion of (.+), avoiding the overlaid Notice\.', '点击 {button} 左侧可见的部分，避开覆盖在上面的 Notice（提示）。'),
    ]
    for pattern, translated in patterns:
        match = re.fullmatch(pattern, text)
        if match and match[1] in BUTTONS:
            return translated.format(button=f'{match[1]}（{BUTTONS[match[1]]}）')
    match = re.fullmatch(r'Click Open for (North|East|West) orchard\.', text)
    if match:
        name = match[1]
        return f'点击 {name} orchard（{dict(North="北部果园", East="东部果园", West="西部果园")[name]}）所在行的 Open（打开）按钮。'
    return None


def translate_case(case):
    instruction = translate_instruction(case['instruction'])
    rubric = {key: [RUBRICS.get(value) for value in values] for key, values in case['rubric'].items()}
    complete = instruction is not None and all(value is not None for values in rubric.values() for value in values)
    return {'instruction_zh': instruction, 'rubric_zh': rubric, 'translation_complete': complete,
            'translation_source_sha256': canonical_hash({'instruction': case['instruction'], 'rubric': case['rubric']})}


def translation_bundle(manifest, collection_sha256):
    return {'schema_version': 1, 'kind': 'human_review_chinese_reading_aid', 'collection_sha256': collection_sha256,
            'scoring_inputs_changed': False,
            'cases': [{'case_id': case['id'], 'instruction_en': case['instruction'], 'rubric_en': case['rubric'], **translate_case(case)}
                      for case in manifest['cases']]}


def translation_markdown(bundle):
    lines = ['# 人工审核任务：中英对照', '', '覆盖65个任务及20个理解案例的参考判断。按钮保留英文名称，以便在原图中定位。译文仅用于阅读，图片和原始评测输入保持不变。',
             '', f'集合哈希：`{bundle["collection_sha256"]}`。', '', '参考判断供你核对，不表示已批准，也不要求模型逐字回答。', '']
    names = {'state': '当前状态', 'error': '错误信息', 'changes': '前后变化', 'next_step': '合理下一步'}
    for case in bundle['cases']:
        lines += [f'## {case["case_id"]}', '', '**任务：** ' + (case['instruction_zh'] or '译文待补充'), '', '原文：' + case['instruction_en'], '']
        for key, values in case['rubric_zh'].items():
            lines.append(f'- **{names[key]}：** ' + ' / '.join(value or '译文待补充' for value in values))
            lines.append('  - 原文：' + ' / '.join(case['rubric_en'][key]))
        lines.append('')
    return '\n'.join(lines)
