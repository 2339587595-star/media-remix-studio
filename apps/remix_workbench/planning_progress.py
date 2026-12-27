"""Wait for an active planning turn without killing it at a fixed 15 minutes."""
import queue
import time


def open_execution_thread(rpc, params, resume):
    if not resume:
        return rpc.request('thread/start', params, timeout=90), False
    try:
        return rpc.request('thread/resume', params, timeout=90), False
    except RuntimeError as error:
        if 'already has an active writer' not in str(error):
            raise
        # Preserve all history without interrupting the desktop's writer.
        return rpc.request('thread/fork', {**params, 'excludeTurns': True}, timeout=90), True


def wait_for_turn(rpc, turn_id, check_cancel, on_event, on_progress,
                  idle_timeout=1200, max_runtime=7200, clock=time.monotonic):
    started = last_activity = last_report = clock()
    events = 0
    last_method = 'turn/start'
    while True:
        check_cancel()
        now = clock()
        if now - started >= max_runtime:
            raise TimeoutError('返修达到两小时保护上限；执行聊天与进度已保留，可接续')
        if now - last_activity >= idle_timeout:
            raise TimeoutError('返修连续20分钟未收到活动；执行聊天与进度已保留，可接续')
        if now - last_report >= 10:
            on_progress({'elapsed_seconds': round(now-started),
                         'idle_seconds': round(now-last_activity),
                         'events_received': events, 'last_event': last_method})
            last_report = now
        try:
            event = rpc.events.get(timeout=min(1, idle_timeout-(now-last_activity), max_runtime-(now-started)))
        except queue.Empty:
            continue
        if event.get('_closed'):
            raise RuntimeError('Codex进程提前关闭；执行聊天与进度已保留')
        params = event.get('params', {})
        other_turn = params.get('turnId') or (params.get('turn') or {}).get('id')
        if other_turn and other_turn != turn_id:
            continue
        method = event.get('method', '')
        if method.startswith(('item/', 'turn/')):
            last_activity = clock()
            last_method = method
            events += 1
        on_event(event)
        if method == 'turn/completed':
            turn = params['turn']
            if turn.get('status') != 'completed':
                raise RuntimeError(str(turn.get('error') or turn.get('status')))
            on_progress({'elapsed_seconds': round(clock()-started), 'idle_seconds': 0,
                         'events_received': events, 'last_event': method, 'completed': True})
            return


def continuation_prompt(bundle, out, consensus, notes):
    return ('继续本线程上次因工作台超时中断的返修，保留已经完成的素材定位、抽帧观察和时间线计算。'
            '不要从头研究全剧或重复打印旧的完整素材目录。临时工具store/load可能随进程结束丢失；'
            '需要时读取保存的输入文件重建变量，不重新做已有观察。\n'
            '本轮资料已精简并更新：\n输入快照（含全部要求、当前镜头与音轨）：'+str(out/'输入快照.json')+
            '\n相关素材、原剧来源账本与音频参照：'+str(out/'素材与原声参照.json')+
            '\n完整素材索引仅缺资料时筛选读取：'+str(out/'完整素材索引_按需读取.json')+
            '\n完整执行约束：'+str(out/'本轮完整执行提示词.txt')+
            '\n当前统一共识：\n'+consensus+'\n本轮补充：\n'+'\n'.join(notes)+
            '\n沿用同一输入版本 '+bundle['source_version']+
            '，原版保留。只补齐尚未落实的声画安排，按本轮outputSchema提交完整可执行方案；'
            '不能把上一轮未完成的参数草案当作已经通过检查，也不能把方案说成已渲染。')
