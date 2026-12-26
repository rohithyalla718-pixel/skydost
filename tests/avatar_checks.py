"""Headless UI checks. No Windows desktop, provider call or microphone."""
from unittest.mock import patch,MagicMock
from types import SimpleNamespace as NS
import unittest,threading,queue,tempfile,time
from skydost.avatar import Dock,Sprite,MENU,WORK,Motion,place
from skydost.diag import Diag
from skydost.runner import Runner,Result

class Checks(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.actions={}
        self.events=queue.Queue()
        self.started=threading.Event()
        def dispatch(ctx):
            if ctx.task.source=='voice':
                ctx.runner.set_status('Listening')
                ctx.runner.set_status('Working')
            cmd=ctx.task.text or 'done'
            if cmd=='hang':
                self.started.set()
                ctx.sleep(5)
            return Result(cmd,'Send “hi” to Maya?' if cmd=='question' else cmd)
        self.runner=Runner(dispatch,Diag(self.tmp.name),lambda k,d:self.events.put((k,d)))
        self.addCleanup(self.runner.shutdown)
        self.root=MagicMock()
        self.root.tk.call.return_value='win32'
        self.root.after.side_effect=lambda ms,fn:fn
        self.root.winfo_screenwidth.return_value=1920
        self.root.winfo_screenheight.return_value=1080
        self.rec=NS(finish=threading.Event())
        self.log=MagicMock()
        self.settings=MagicMock()
        self.quit=MagicMock()
        for path in ['tkinter.Canvas','tkinter.Text','tkinter.Entry','tkinter.Menu','tkinter.Toplevel','tkinter.Frame','tkinter.Label','tkinter.Button','PIL.ImageTk.PhotoImage']:
            obj=patch(path)
            obj.start()
            self.addCleanup(obj.stop)
        area=patch('skydost.avatar.monitor_at',return_value=(0,0,1920,1080))
        area.start()
        self.addCleanup(area.stop)
        self.d=Dock(self.root,self.runner,self.rec,self.log,self.settings,self.quit)
        self.d.card.winfo_reqheight.return_value=60
        self.menu={c.kwargs['label']:c.kwargs['command'] for c in self.d.menu.add_command.call_args_list}
        self.e=NS(x_root=950,y_root=38)

    def flush(self):
        self.assertTrue(self.runner.wait_idle(3))
        states=[]
        while not self.events.empty():
            self.d.event(*self.events.get())
            states.append(self.d.motion.state)
        return states

    def click(self):
        self.d.press(self.e)
        self.d.release(self.e)

    def test_initial(self):
        self.root.overrideredirect.assert_called_with(True)
        self.root.attributes.assert_any_call('-topmost',True)
        self.root.attributes.assert_any_call('-transparentcolor','#010203')
        self.assertEqual((self.d.motion.state,self.d.box,self.d.answer,self.d.x,self.d.y),('Rest',False,'',894,5))
        self.d.card.deiconify.assert_not_called()
        self.assertTrue(any('SkyDost' in str(c.kwargs.get('text')) for c in self.d.canvas.itemconfig.call_args_list))

    def test_drag(self):
        self.d.press(self.e)
        self.d.move(NS(x_root=1130,y_root=128))
        self.d.release(self.e)
        self.d.tick()
        self.assertEqual((self.d.x,self.d.y,self.d.ticket),(1074,95,None))
        self.assertEqual(place(-400,30,168,172,(-1920,0,0,1080)),(-400,30))

    def test_single(self):
        self.click()
        self.d.ticket()
        self.assertTrue(self.d.box)
        self.click()
        self.d.ticket()
        self.assertFalse(self.d.box)

    def test_repeat_and_approval(self):
        for cmd in ('done','failed','question','done'):
            self.d.entry.get.return_value=cmd
            self.d.send()
            self.assertEqual(self.d.motion.state,'Working')
            texts=[c.kwargs.get('text') for c in self.d.canvas.itemconfig.call_args_list]
            self.assertIn('◐ Working…',texts)
            expected={'done':'Success','failed':'Failed','question':'Question'}[cmd]
            self.assertEqual(self.flush()[-1],expected)
            if cmd=='question':
                self.assertIsNone(self.d.expire)
                self.assertEqual(self.d.answer,'Send “hi” to Maya?')

    def test_voice(self):
        self.click()
        self.click()
        self.assertEqual(self.d.motion.state,'Listening')
        states=self.flush()
        self.assertIn('Working',states[states.index('Listening')+1:])
        self.assertEqual(states[-1],'Success')
        self.assertFalse(self.d.box)

    def test_menu(self):
        self.d.popup(self.e)
        self.assertEqual(list(self.menu),['Stop','Export log','Settings','Quit'])
        self.menu['Export log']()
        self.menu['Settings']()
        self.log.assert_called_once()
        self.settings.assert_called_once()

    def test_stop(self):
        self.d.submit('hang',False)
        self.assertTrue(self.started.wait(1))
        self.menu['Stop']()
        self.assertEqual(self.flush()[-1],'Rest')
        self.assertFalse(self.d.closed)
        self.d.submit('done',False)
        self.assertEqual(self.flush()[-1],'Success')
        self.assertEqual(self.d.answer,'done')

    def test_escape(self):
        self.d.submit('hang',False)
        self.assertTrue(self.started.wait(1))
        self.d.escape()
        self.assertEqual(self.d.motion.state,'Working')
        self.d.escape()
        self.assertEqual(self.flush()[-1],'Rest')

    def test_quit(self):
        self.menu['Quit']()
        self.assertTrue(self.d.closed)
        self.quit.assert_called_once()

    def test_layers(self):
        s=self.d.sprite
        a,b=s.frame('Rest',9,breath=0.0),s.frame('Rest',27,breath=1.0)  # RC28 breathing
        self.assertEqual(a.size,(132,112))
        self.assertNotEqual(a.tobytes(),b.tobytes())
        c,d=[s.frame('Working',n) for n in (5,23)]
        self.assertNotEqual(c.tobytes(),d.tobytes())
        self.assertNotEqual(s.frame('Success',10).tobytes(),a.tobytes())
        self.assertNotEqual(s.frame('Question',10).tobytes(),s.frame('Failed',10).tobytes())

if __name__=='__main__':unittest.main(verbosity=2)
