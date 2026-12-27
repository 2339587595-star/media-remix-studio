"""Separate missing creative decisions from processing that has not run yet."""
class NeedsDecision(ValueError):
    pass


PLANNING_CONTRACT = '''
方案阶段与执行阶段分开：本回合填写可执行参数，后台随后净化音频、混音、渲染并返回真实文件。
未渲染、未听审、尚待用户试听、未取得导出回执，都不是素材缺失，也不能列为阻塞项。
applied仅表示落实到方案，不表示用户已经验收。不要把阶段说明或历史资料用途写进unresolved。
blocking_issues只填写无法继续的真实问题：主体身份不明、关键源文件确实不可用、要求存在无法自主协调的冲突。
unresolved记录尚未落实的具体要求；允许部分粗剪时仍执行其余部分，结果明确标记待补，绝不声称全部满足。
接口没有某字段不等于技术上做不到。先查已有工具、已登记的预处理素材、同场蒙太奇与用户已授权的替代方案。
确需当前接口以外的处理时，给出具体镜头、源位置、所需操作及保留条件，交制片处理；不要笼统说无法制作。
保留一个动作不等于连续保留整个等待过程。用户允许蒙太奇时，用进入、关键动作、反应组成短链路，避免拖长原片。
不得用人声隔离处理巴掌音效；明确获准替换时可用已登记独立音效，并如实注明来源。
'''


def check_delivery(bundle, plan):
    blockers = plan.get('blocking_issues', [])
    if blockers:
        raise NeedsDecision('需要确认：' + '；'.join(blockers))
    pending = plan.get('unresolved', []) or [r['detail'] for r in plan['requirement_results'] if r['status'] == 'unresolved']
    if pending and not bundle.get('allow_partial_rough'):
        raise NeedsDecision('需要确认处理取舍：' + '；'.join(pending))


def allows_partial(state):
    if state.get('delivery_policy', {}).get('allow_partial_rough') is True:
        return True
    text = '\n'.join(state.get('instruction_notes', {}).values())
    return any(phrase in text for phrase in ('允许部分粗剪', '不把整个任务判失败', '先出可执行粗剪，个别缺失'))
