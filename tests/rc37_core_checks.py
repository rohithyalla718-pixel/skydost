import unittest,threading,time,tempfile
from skydost.runner import Runner,Result,DONE
from skydost.diag import Diag
from skydost.pointer import check
from skydost.monitor import LiveMonitor

class Lifecycle(unittest.TestCase):
    def runner(self,fn,**kw):
        d=tempfile.TemporaryDirectory();self.addCleanup(d.cleanup)
        r=Runner(fn,Diag(d.name),**kw);self.addCleanup(r.shutdown);return r
    def test_persistent_worker(self):
        ids=[]
        def run(c):
            for _ in range(3):c.step('observe',lambda:ids.append(threading.get_ident()))
            return Result(DONE,'verified')
        r=self.runner(run)
        for _ in range(3):r.submit('next');self.assertTrue(r.wait_idle(2))
        self.assertEqual(len(ids),9);self.assertEqual(len(set(ids)),1)
    def test_timeout_recovery_blocks_late_input(self):
        gate=threading.Event();late=threading.Event();actions=[]
        def run(c):
            if c.text=='hang':
                def stuck():
                    gate.wait(3)
                    try:check();actions.append('old')
                    finally:late.set()
                c.step('hung',stuck,.05)
            else:c.step('new',lambda:actions.append('new'))
            return Result(DONE,'verified')
        r=self.runner(run)
        t=r.submit('hang');self.assertTrue(r.wait_idle(2));self.assertTrue(t.finished)
        r.submit('next');self.assertTrue(r.wait_idle(2));gate.set();self.assertTrue(late.wait(2))
        self.assertEqual(actions,['new']);self.assertEqual(r.status,'Ready')
    def test_shutdown_revokes_running_step(self):
        gate=threading.Event();entered=threading.Event();late=threading.Event();actions=[]
        def run(c):
            def action():
                entered.set();gate.wait(3)
                try:check();actions.append('bad')
                finally:late.set()
            c.step('write',action)
            return Result(DONE,'verified')
        r=self.runner(run);r.submit('go');self.assertTrue(entered.wait(2));r.shutdown();gate.set()
        self.assertTrue(late.wait(2));self.assertFalse(actions)
        with self.assertRaises(RuntimeError):r.submit('next')
    def test_bad_ui_callback(self):
        def bad(*a):raise ValueError('UI unavailable')
        r=self.runner(lambda c:Result(DONE,'verified'),on_event=bad)
        for _ in range(2):r.submit('next');self.assertTrue(r.wait_idle(2))
    def test_expired_context_no_dispatch(self):
        calls=[];contexts=[]
        def run(c):contexts.append(c);return Result(DONE,'verified')
        r=self.runner(run);r.submit('one');self.assertTrue(r.wait_idle(2))
        with self.assertRaises(Exception):contexts[0].step('stale',lambda:calls.append(1))
        self.assertFalse(calls)
    def test_monitor_failure_no_stale_snapshot(self):
        class P:
            def screen_state(self,*a):raise OSError('UI lost')
        m=LiveMonitor(P());m._state='old';self.assertIsNone(m.refresh())
    def test_watchdog_new_command(self):
        release=threading.Event();actions=[]
        def run(c):
            if c.text=='old':release.wait(2);c.step('stale',lambda:actions.append('bad'))
            else:c.step('new',lambda:actions.append('good'))
            return Result(DONE,'verified')
        r=self.runner(run,task_deadline=.1,grace=.05)
        r.submit('old');self.assertTrue(r.wait_idle(1));r.submit('new');self.assertTrue(r.wait_idle(1))
        release.set();time.sleep(.1);self.assertEqual(actions,['good'])

    def test_plan_changed_tab(self):
        from skydost.selftest import Rig
        from skydost.screen import ScreenState
        from unittest.mock import patch,Mock
        rig=Rig()
        self.addCleanup(rig.runner.shutdown)
        a=rig.asst
        before=ScreenState(app="chrome.exe",tab_url="https://example.org/")
        after=ScreenState(app="chrome.exe",tab_url=before.tab_url)
        before.tab_id="a"
        after.tab_id="b"
        a._screen=Mock(side_effect=[before,after])
        a._exec_plan_step=Mock()
        with patch("skydost.planner.llm_plan",return_value=[{"do":"click","target":"Home"}]):
            rig.runner.dispatcher=lambda c:a.do_plan(c,None,"choose Home")
            result,_,idle=rig.say("choose Home")
        self.assertTrue(idle)
        self.assertEqual(result["outcome"],"question")
        a._exec_plan_step.assert_not_called()

    def test_wrong_destination(self):
        from skydost.planner import grounded
        self.assertFalse(grounded({"do":"open_app","target":"chrome"},"Brave open chey"))
        self.assertTrue(grounded({"do":"open_app","target":"chrome"},"Chrome open chey"))
        self.assertFalse(grounded({"do":"type","text":"extra"},"type hello"))

    def test_receipt_exact(self):
        from skydost.person_flow import receipt
        from skydost.screen import ScreenState, Element
        e=Element(name="this is a different message",role="Text",meta={"kind":"outgoing"})
        st=ScreenState(elements=[e])
        self.assertEqual(receipt(st,"hi"),0)
        self.assertEqual(receipt(st,e.name),1)

    def test_submit_from_result(self):
        block=threading.Event()
        def run(c):
            if c.text=="next":block.wait(2)
            return Result(DONE,"ok")
        r=self.runner(run)
        def cb(kind,data):
            if kind=="result" and data["id"]==1:r.submit("next")
        r.on_event=cb
        r.submit("first")
        self.assertFalse(r.wait_idle(.1))
        block.set()
        self.assertTrue(r.wait_idle(2))

if __name__=="__main__":unittest.main()
