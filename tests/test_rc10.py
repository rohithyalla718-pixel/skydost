from types import SimpleNamespace as NS
from unittest.mock import patch
from skydost.platform_win import WindowsPlatform
from skydost.targeting import settings_window,control,resolve_app
from skydost.screen import Element
from skydost.caption import resolve
from skydost.lang import parse

def test_settings_host():
    assert settings_window("applicationframehost.exe","Settings")
    assert settings_window("systemsettings.exe","Windows Update")
    assert not settings_window("chrome.exe","Settings")
    assert not settings_window("applicationframehost.exe","Paint")
    for q in ('close the settings','close settings','settings ni close chey'):
        assert parse(q)[0].kind=='close_settings'

def test_zoom_dirs():
    import os
    path=os.path.join('/example','Zoom','bin','Zoom.exe')
    with patch.dict(os.environ,{'APPDATA':'/example'}),patch('os.path.isfile',lambda x:x==path),patch('shutil.which',return_value=None):
        assert WindowsPlatform.find_app(None,'zoom')==path
    assert resolve_app('Zoom',{'Zoom Workplace':'Zoom.exe','Zoom Installer':'setup.exe'})==('Zoom Workplace','Zoom.exe')

def test_frame_name():
    for action in ('minimize','maximize','restore','close'):
        name=action.title()+' Settings'
        button=NS(Name=name,ControlTypeName='ButtonControl',IsOffscreen=False,IsEnabled=True,AutomationId='',
                  BoundingRectangle=NS(left=1500,top=0,right=1550,bottom=40),Element=NS(GetRuntimeId=lambda:[18]))
        root=NS(ControlTypeName='WindowControl',AutomationId='',GetChildren=lambda:[button])
        p=NS(user32=NS(),pointer=NS(guard=lambda h:None,bounds=lambda h:(0,0,1600,1000)))
        with patch.dict('sys.modules',uiautomation=NS(ControlFromHandle=lambda h:root)),patch('skydost.caption.native',return_value=None):
            assert resolve(p,11,action).name==name

def test_settings_targets():
    els=[Element('Wi-Fi','ToggleButton'),Element('Wi-Fi','Button'),Element('Find a setting','Edit'),Element('Options list','Button')]
    assert control(els,'wifi') is els[1]
    assert control(els,'search') is els[2]
    assert control(els+[Element('Wi-Fi','Button')],'wifi') is None
