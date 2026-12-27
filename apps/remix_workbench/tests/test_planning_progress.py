import sys
import queue
import unittest
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from planning_progress import wait_for_turn, continuation_prompt, open_execution_thread
from unittest.mock import Mock


class ProgressTests(unittest.TestCase):
    def run_events(self, events, idle=1200, cap=7200, cancel=lambda:None):
        now=[0]
        class Events:
            def get(self,timeout):
                if events:
                    delay,event=events.pop(0);now[0]+=delay
                    if event is not None:return event
                else:now[0]+=timeout
                raise queue.Empty()
        receipts=[]
        wait_for_turn(SimpleNamespace(events=Events()),'turn1',cancel,lambda e:None,receipts.append,
                      idle_timeout=idle,max_runtime=cap,clock=lambda:now[0])
        return receipts

    def test_progress_continues_beyond_old_15_minute_limit(self):
        e={'method':'item/completed','params':{'turnId':'turn1'}}
        done={'method':'turn/completed','params':{'turn':{'id':'turn1','status':'completed'}}}
        r=self.run_events([(600,e),(600,e),(600,done)])
        self.assertTrue(r[-1]['completed']);self.assertEqual(r[-1]['elapsed_seconds'],1800)

    def test_inactivity_and_total_runtime_have_distinct_limits(self):
        with self.assertRaisesRegex(TimeoutError,'未收到活动'):self.run_events([],idle=3)
        e={'method':'item/completed','params':{'turnId':'turn1'}}
        with self.assertRaisesRegex(TimeoutError,'保护上限'):self.run_events([(2,e)]*5,idle=4,cap=5)

    def test_other_turn_cannot_finish_this_task(self):
        other={'method':'turn/completed','params':{'turn':{'id':'other','status':'completed'}}}
        with self.assertRaises(TimeoutError):self.run_events([(1,other)],idle=3)

    def test_cancellation_and_closed_process(self):
        def cancel():raise InterruptedError('cancelled')
        with self.assertRaises(InterruptedError):self.run_events([],cancel=cancel)
        with self.assertRaisesRegex(RuntimeError,'提前关闭'):self.run_events([(1,{'_closed':True})])

    def test_resume_uses_paths_not_old_large_prompt(self):
        p=continuation_prompt({'source_version':'saved1','prompt':'OLD_BULK'*1000},Path('saved'),'LATEST_RULES',['CONTINUE_CHECKPOINT'])
        self.assertNotIn('OLD_BULK',p);self.assertIn('LATEST_RULES',p)
        self.assertIn('CONTINUE_CHECKPOINT',p);self.assertIn('输入快照.json',p)

    def test_busy_writer_forks_history_without_starting_empty(self):
        rpc=Mock();rpc.request.side_effect=[RuntimeError('thread old already has an active writer'),{'thread':{'id':'fork'}}]
        thread,forked=open_execution_thread(rpc,{'threadId':'old'},'old')
        self.assertTrue(forked);self.assertEqual(thread['thread']['id'],'fork')
        self.assertEqual([c.args[0] for c in rpc.request.call_args_list],['thread/resume','thread/fork'])

    def test_other_resume_failure_is_not_silently_forked(self):
        rpc=Mock();rpc.request.side_effect=RuntimeError('missing history')
        with self.assertRaisesRegex(RuntimeError,'missing history'):open_execution_thread(rpc,{'threadId':'old'},'old')
        self.assertEqual(rpc.request.call_count,1)

if __name__=='__main__':unittest.main()
