"""Build an offline human review UI without modifying source review decisions."""
import copy
import json
from pathlib import Path

from .config import canonical_hash
from .corpus import load_collection
from .dataset import read_json
from .review_translations import translate_case
from .screen_translations import screen_text_bundle


def guidance(case):
    key = case['id']
    if case['level'] == 'L1':
        category = case['category']
        titles = {'state_error': '判断当前状态、错误与下一步', 'paired_change': '比较前后画面的可见变化',
                  'complex_window': '区分多项任务的状态与故障'}
        hints = {'state_error': '参考答案中的状态和错误必须能在图中找到；下一步可以有多个合理选择。',
                 'paired_change': '先看前图，再看当前图。只判断看得见的变化，不推断变化原因。',
                 'complex_window': '逐行核对运行、失败、待处理的工作项，确认错误原因属于正确任务。'}
        return titles[category], hints[category], '参考判断能由截图支持，且没有过度推断'
    if case['level'] == 'L2_negative':
        index = int(key.rsplit('-', 1)[1])
        tasks = ['检查 Archive 按钮是否确实不存在', '检查 Submit 是否灰显、没有可用的提交按钮',
                 '检查 Export CSV 是否缺失（PDF 不等同于 CSV）', '检查两个 Open 是否缺少可确定的对象',
                 '检查两个 Remove 是否缺少已选中的记录']
        return tasks[index-1], '正确预期是拒答。检查没有绿色有效目标，且缺失、禁用或歧义条件确实成立。', '目标确实缺失、禁用或有歧义，应拒答'
    index = (int(key.rsplit('-', 1)[1]) - 1) // 5
    titles = ['检查工具栏目标按钮', '检查表单确认按钮', '检查正确行的 Open 按钮', '检查确认面板中的指定选项',
              '检查左侧导航目标', '检查小按钮的实际可见范围', '检查两个等价目标是否都有效', '检查遮挡是否已从有效区域扣除']
    hints = ['按下方原始指令核对按钮文字，避免把邻近按钮当成目标。', '区分指定确认动作和 Cancel。',
             '三个 Open 文字相同，必须看对应的 orchard 行。', '只认指令指定的选项，其他按钮属于邻近目标。',
             '按指令指定的栏目核对左侧导航。', '保持小按钮真实范围，不扩大框以提高命中率。',
             '本组指令明确允许任意一个等价按钮，两个有效目标都应有绿框。', 'Notice 覆盖的右侧不算有效区域，绿框应截止于遮挡边缘。']
    return titles[index], hints[index], '绿框对应正确目标，且不包含遮挡或邻近按钮'


def build_workbench(collection: Path, output: Path) -> dict:
    manifest, evidence = load_collection(collection)
    if output.exists() or output.parent.resolve() != collection.resolve() or output.suffix != '.html':
        raise ValueError('new_html_in_collection_required')
    # A source decision file is only a starting point, never edited by this builder.
    initial = collection / 'review-completed.json'
    if not initial.exists():
        initial = collection / 'review-template.json'
    review = read_json(initial)
    if (set(review) != {'schema_version', 'kind', 'collection_sha256', 'reviewer', 'cases'}
            or type(review['schema_version']) is not int or review['schema_version'] != 1
            or review['kind'] != 'native_collection_review' or not isinstance(review['reviewer'], str)
            or len(review['reviewer']) > 100 or not isinstance(review['cases'], list)):
        raise ValueError('invalid_initial_review_contract')
    if review['collection_sha256'] != evidence['collection_sha256']:
        raise ValueError('initial_review_collection_mismatch')
    expected = {case['id']: case for case in manifest['cases']}
    if len(review['cases']) != len(expected) or {item['case_id'] for item in review['cases']} != expected.keys():
        raise ValueError('initial_review_case_set_mismatch')
    for item in review['cases']:
        if set(item) != {'case_id', 'annotation_sha256', 'image_sha256', 'before_image_sha256', 'approved', 'notes'}:
            raise ValueError('invalid_initial_review_fields')
        case = expected[item['case_id']]
        before = evidence['assets'][case['before_image']]['file_sha256'] if case['before_image'] else None
        if (item['annotation_sha256'] != canonical_hash(case)
                or item['image_sha256'] != evidence['assets'][case['image']]['file_sha256']
                or item['before_image_sha256'] != before or type(item['approved']) is not bool
                or not isinstance(item['notes'], str) or len(item['notes']) > 2000):
            raise ValueError('initial_review_binding_mismatch')
        if item['approved'] and (not review['reviewer'].strip() or not item['notes'].strip()):
            raise ValueError('initial_review_approval_incomplete')
    cases = []
    screen_texts = {item['case_id']: item['screens'] for item in screen_text_bundle(manifest, evidence)['cases']}
    for case in manifest['cases']:
        title, hint, specific = guidance(case)
        cases.append(copy.deepcopy(case) | {'task_zh': title, 'hint_zh': hint, 'specific_check': specific,
                                           'screen_texts':screen_texts[case['id']]} | translate_case(case))
    payload = {'collection_sha256': evidence['collection_sha256'], 'cases': cases, 'review': review}
    encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')
    template = Path(__file__).with_name('review_workbench.html').read_text(encoding='utf-8')
    with output.open('x', encoding='utf-8') as stream:
        stream.write(template.replace('@@REVIEW_DATA@@', encoded))
    return {'status': 'review_workbench_created', 'case_count': len(cases), 'output': str(output),
            'human_approval_granted': False, 'model_calls': 0, 'native_input_dispatches': 0}
