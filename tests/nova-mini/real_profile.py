"""Visual validation using the real Nova configuration; requires installed includes/scripts."""
import os,json,subprocess,socket,time,pathlib,signal,argparse,tempfile,shutil
parser=argparse.ArgumentParser(description='Exercise the installed Nova profile on a private virtual output, with real GTK modules.')
parser.add_argument('--runtime',required=True);parser.add_argument('--module',required=True);parser.add_argument('--artifacts',required=True)
parser.add_argument('--dark',action='store_true')
parser.add_argument('--clock-minute',action='store_true',help='Capture the next real minute rollover')
a=parser.parse_args();r=pathlib.Path(a.artifacts).resolve();r.mkdir(parents=True,exist_ok=True)
runtime=pathlib.Path(a.runtime).resolve();repo=pathlib.Path(__file__).resolve().parents[2]
assert str(runtime)!=os.environ.get('XDG_RUNTIME_DIR'), 'Use an isolated compositor'
temporary=tempfile.TemporaryDirectory(prefix='nova-profile-');control_root=pathlib.Path(temporary.name)
e=dict(os.environ,XDG_RUNTIME_DIR=str(runtime),WAYLAND_DISPLAY='wayland-1')
e['HYPRLAND_INSTANCE_SIGNATURE']=next(p.name for p in (runtime/'hypr').iterdir() if (p/'.socket.sock').exists())
def hypr(*args):return subprocess.check_output(['hyprctl',*args],env=e,text=True)
assert all(m['name']!='NOVA-REAL' for m in json.loads(hypr('-j','monitors')))
print(hypr('output','create','headless','NOVA-REAL'))
print(hypr('keyword','monitor','NOVA-REAL,1920x1080@60,2000x0,1'))
config=json.loads((repo/'config/waybar/configs/[Deblestia] Nova 2').read_text())[0]
config.update(output='NOVA-REAL',exclusive=False,ipc=False)
(r/'real-config.json').write_text(json.dumps(config))
env=dict(e,PULSE_SERVER='unix:'+os.environ['XDG_RUNTIME_DIR']+'/pulse/native',PIPEWIRE_RUNTIME_DIR=os.environ['XDG_RUNTIME_DIR'],GTK_MODULES=str(pathlib.Path(a.module).resolve()),NOVA_MINI_SOCKET=str(control_root/'real.sock'),NOVA_PANEL_SOCKET=str(control_root/'panel.sock'),NOVA_LIQUID_COMPACT_HEIGHT='32',NOVA_LIQUID_COMPACT_WIDTH='190',NOVA_MINI_DELAY='2200',NOVA_MINI_HIDE_DELAY='1500',NOVA_LIQUID_FPS='30')
hypr('dispatch','focusmonitor','NOVA-REAL')
fixture=subprocess.Popen(['/usr/bin/python3',str(repo/'tests/nova-mini/maximized_fixture.py')],env=dict(e,NOVA_TEST_DARK=str(int(a.dark))),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
def client_geometry():
 clients=[c for c in json.loads(hypr('-j','clients')) if c['pid']==fixture.pid]
 assert len(clients)==1,clients
 c=clients[0];assert c['fullscreen']==1,c
 return c['at'],c['size']
log=(r/'real.log').open('w');p=subprocess.Popen(['waybar','-c',str(r/'real-config.json'),'-s',str(repo/'config/waybar/styles/[Deblestia] Nova 2.css')],env=env,stdout=log,stderr=log,start_new_session=True)
panel_log=(r/'panel.log').open('w');panel=subprocess.Popen(['/usr/bin/python3',str(repo/'config/waybar/nova-mini/panel.py'),'NOVA-REAL',str(control_root/'panel.sock')],env=env,stdout=panel_log,stderr=panel_log,start_new_session=True)
s=socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM);reply=control_root/'real-reply.sock';reply.unlink(missing_ok=True);s.bind(str(reply));s.settimeout(2)
def send(cmd):s.sendto(cmd.encode(),str(control_root/'real.sock'))
def state():send('status');return json.loads(s.recv(4096))
def namespaces():
 result=set()
 for output in json.loads(hypr('-j','layers')).values():
  for surfaces in output.get('levels',{}).values():
   result.update(layer.get('namespace') for layer in surfaces)
 return result
def layer_surface(name):
 for output,detail in json.loads(hypr('-j','layers')).items():
  for surfaces in detail.get('levels',{}).values():
   for layer in surfaces:
    if layer.get('namespace')==name:return output,layer
 raise AssertionError(f'Layer {name} is not mapped')
def assert_layer_inside_monitor(name):
 output,layer=layer_surface(name)
 monitor=next(m for m in json.loads(hypr('-j','monitors')) if m['name']==output)
 x,y,w,h=(int(layer[k]) for k in ('x','y','w','h'))
 assert x>=monitor['x'] and y>=monitor['y'],(name,layer,monitor)
 assert x+w<=monitor['x']+monitor['width'] and y+h<=monitor['y']+monitor['height'],(name,layer,monitor)
 return {'monitor':output,'x':x,'y':y,'width':w,'height':h}
def wait_namespace(name,visible=True,limit=12):
 end=time.monotonic()+limit
 while time.monotonic()<end:
  if (name in namespaces())==visible:return
  time.sleep(.05)
 raise AssertionError(f'Layer {name} visibility expected={visible}; got {namespaces()}\n{hypr("-j","layers")}')
def move(x,y):hypr('dispatch','movecursor',f'{2000+x} {y}')
def wait(name,limit=6):
 end=time.monotonic()+limit
 while time.monotonic()<end:
  result=state()
  if result['state']==name:return result
  time.sleep(.025)
 print('Cursor on timeout:',hypr('-j','cursorpos'));print('Monitors:',hypr('-j','monitors'));print('Layers:',hypr('-j','layers'));raise AssertionError(result)
def shot(name):subprocess.run(['grim','-l','0','-o','NOVA-REAL',str(r/(name+'.png'))],env=e,check=True)
def sequence(prefix,final):
 samples=[];start=time.monotonic()
 for index in range(80):
  value=state();samples.append({'seconds':time.monotonic()-start,**value})
  if index in (0,1,3) or value['state']==final:
   shot(f'{prefix}-{index:03d}')
   if index==1:shutil.copy2(r/f'{prefix}-{index:03d}.png',r/('real-split.png' if prefix=='real-expand' else 'real-merge.png'))
  if value['state']==final:break
  time.sleep(.025)
 else:raise AssertionError(samples[-1])
 (r/(prefix+'.json')).write_text(json.dumps(samples,indent=2))
 return samples[-1]
try:
 wait_namespace('nova-dock',True);time.sleep(.25);shot('real-dock');dock_bounds=assert_layer_inside_monitor('nova-dock')
 end=time.monotonic()+10
 while not any(c['pid']==fixture.pid for c in json.loads(hypr('-j','clients'))):
  assert time.monotonic()<end, 'Fixture did not map'
  time.sleep(.1)
 hypr('dispatch','focuswindow',f'pid:{fixture.pid}');hypr('dispatch','fullscreen','1');time.sleep(.3)
 baseline_geometry=client_geometry()
 time.sleep(3);move(960,200);wait('HIDDEN');time.sleep(.2);move(960,0)
 sequence('real-appear','MINI_BAR');shot('real-slime');print('mini:',wait('MINI_BAR'),flush=True);move(100,200);time.sleep(.2);shot('real-mini')
 assert state()['compact_controls']>=2, 'Compact clock and media controls should be available'
 move(960,18);time.sleep(.9);assert state()['state']=='MINI_BAR',state()
 move(100,0)
 if a.clock_minute:
  edge=(int(time.time())//60+1)*60
  print('Waiting for real minute rollover',flush=True)
  while time.time()<edge-.4:time.sleep(min(.2,max(.001,edge-.4-time.time())))
  samples=[]
  while time.time()<edge+.6:
   samples.append({'wall_time':time.time(),'expected':time.strftime('%H:%M')});shot(f'clock-{len(samples):03d}')
  (r/'clock.json').write_text(json.dumps(samples,indent=2))
 send('hold visual');print('full:',sequence('real-expand','NOVA_FULL'),flush=True);wait_namespace('nova-panel',True);shot('real-full');shot('real-dock');panel_bounds=assert_layer_inside_monitor('nova-panel');assert client_geometry()==baseline_geometry
 move(960,200);send('release visual');wait('NOVA_COLLAPSING');print('return:',sequence('real-collapse','MINI_BAR'),flush=True);shot('real-mini-return')
 # Short test delays can finish retraction between two status requests. Keep
 # the validation deterministic while still sampling the state when observable.
 if state()['state']!='HIDDEN':
  wait('SLIME_RETRACTING');sequence('real-retract-sequence','HIDDEN')
 shot('real-retract');print('end:',wait('HIDDEN'),flush=True);wait_namespace('nova-panel',False);shot('real-hidden');assert client_geometry()==baseline_geometry
 monitor=next(m for m in json.loads(hypr('-j','monitors')) if m['name']=='NOVA-REAL');assert monitor['reserved']==[0,0,0,0],monitor['reserved']
 # Check the trigger away from the central capsule as well.
 move(100,200);move(100,0);wait('MINI_BAR');move(100,200);wait('HIDDEN')
 (r/'panel-geometry.json').write_text(json.dumps({'panel':panel_bounds,'dock':dock_bounds},indent=2)+'\n')
 print('PASS real Nova profile: central clock, panel/dock inside monitor, full cycle, off-centre edge',flush=True)
finally:
 fixture.terminate();fixture.wait(timeout=5)
 panel.terminate();panel.wait(timeout=5);panel_log.close()
 os.killpg(p.pid,signal.SIGTERM);p.wait(timeout=5);s.close();reply.unlink(missing_ok=True);log.close();hypr('output','remove','NOVA-REAL');temporary.cleanup()
