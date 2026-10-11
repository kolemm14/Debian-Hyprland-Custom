"""Real per-output lifecycle, scale, hotplug and cleanup regression test."""
import json,os,pathlib,subprocess,tempfile,time,socket
import argparse
parser=argparse.ArgumentParser(description='Supervisor/hotplug test in a separate Hyprland runtime only.')
parser.add_argument('--runtime',required=True);parser.add_argument('--module',required=True)
args=parser.parse_args();runtime=pathlib.Path(args.runtime).resolve()
assert str(runtime)!=os.environ.get('XDG_RUNTIME_DIR'), 'Use an isolated compositor'
instances=[p for p in (runtime/'hypr').iterdir() if (p/'.socket.sock').exists()]
assert len(instances)==1
e=dict(os.environ,XDG_RUNTIME_DIR=str(runtime),HYPRLAND_INSTANCE_SIGNATURE=instances[0].name,
       WAYLAND_DISPLAY=next(p.name for p in runtime.glob('wayland-*') if not p.name.endswith('.lock')))
repo=pathlib.Path(__file__).resolve().parents[2];script=repo/'config/waybar/nova-mini/controller.py' 
def hypr(*args):return subprocess.check_output(['hyprctl',*args],env=e,text=True)
monitors=json.loads(hypr('-j','monitors'))
assert all(m['name']!='NOVA-TEST-2' for m in monitors)
hypr('output','create','headless','NOVA-TEST-2')
hypr('keyword','monitor','NOVA-TEST-2,1280x720@60,auto,1')
with tempfile.TemporaryDirectory() as d:
 p=pathlib.Path(d);(p/'configs').mkdir();(p/'styles').mkdir()
 config={'output':monitors[0]['name'],'layer':'overlay','height':52,'exclusive':False,'modules-center':['clock'],'clock':{'format':'{:%H:%M}','interval':60}};(p/'configs/[Deblestia] Nova 2').write_text(json.dumps([config]));(p/'styles/[Deblestia] Nova 2.css').write_text('window#waybar {background:transparent;} label {color:white;padding:8px;}')
 settings={'collapse_delay_ms':60000,'hide_delay_ms':60000,'shortcut':'SUPER CTRL, F10'};(p/'settings.json').write_text(json.dumps(settings))
 out=(p/'log').open('w');proc=subprocess.Popen(['python3',str(script),'run','--module',str(pathlib.Path(args.module).resolve()),'--config-root',str(p),'--settings',str(p/'settings.json')],env=e,stdout=out,stderr=out)
 def ask(action,output=None):
  s=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM);s.settimeout(3);s.connect(str(runtime/'nova-mini/control.sock'));s.sendall((json.dumps({'action':action,'output':output})+'\n').encode());answer=json.loads(s.recv(8192));s.close();return answer
 def until(predicate):
  end=time.monotonic()+6
  while time.monotonic()<end:
   try:
    value=ask('status')
    if predicate(value):return value
   except (OSError,ValueError):pass
   time.sleep(.1)
  raise AssertionError(value)
 try:
  initial=until(lambda s:len(s)==2 and all(v['state'] and v['state']['ready'] for v in s.values()))
  first,second=list(initial);ask('open',second)
  opened=until(lambda s:s[second]['state']['state']=='NOVA_FULL')
  assert opened[first]['state']['state']=='HIDDEN',opened
  print('PASS independent monitor states',flush=True)
  hypr('keyword','monitor','NOVA-TEST-2,1024x768@60,auto,1.25');time.sleep(.5)
  resized=ask('status');assert {k:v['pid'] for k,v in resized.items()}=={k:v['pid'] for k,v in initial.items()}
  print('PASS scale/resolution change retains module processes',flush=True)
  hypr('output','remove','NOVA-TEST-2');until(lambda s:len(s)==1)
  hypr('output','create','headless','NOVA-TEST-2');after=until(lambda s:len(s)==2 and all(v['state'] and v['state']['ready'] for v in s.values()))
  assert after['NOVA-TEST-2']['pid']!=initial['NOVA-TEST-2']['pid']
  print('PASS virtual monitor removal/reconnection',flush=True)
  ask('stop');proc.wait(5);assert not pathlib.Path(str(runtime/'nova-mini/control.sock')).exists()
  assert not list((runtime/'nova-mini').glob('*.sock'))
  print('PASS supervisor shutdown clears sockets',flush=True)
 finally:
  if proc.poll() is None:proc.terminate();proc.wait(5)
  out.close();print((p/'log').read_text());hypr('output','remove','NOVA-TEST-2')
