"""Run GTK tests on a virtual output whose frame clock cannot be occluded by the IDE."""
import argparse
import json
import os
from pathlib import Path
import subprocess

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--runtime',required=True);p.add_argument('--executable',required=True)
a=p.parse_args();runtime=Path(a.runtime).resolve()
assert str(runtime)!=os.environ.get('XDG_RUNTIME_DIR'), 'Use a separate compositor'
instances=[x for x in (runtime/'hypr').iterdir() if (x/'.socket.sock').exists()]
assert len(instances)==1
sockets=[x.name for x in runtime.glob('wayland-*') if not x.name.endswith('.lock')]
env=dict(os.environ,XDG_RUNTIME_DIR=str(runtime),WAYLAND_DISPLAY=sockets[0],
         HYPRLAND_INSTANCE_SIGNATURE=instances[0].name,NOVA_TEST_MONITOR_X='6000')
def hypr(*args):return subprocess.check_output(['hyprctl',*args],env=env,text=True)
assert all(m['name']!='NOVA-NATIVE-TEST' for m in json.loads(hypr('-j','monitors')))
hypr('output','create','headless','NOVA-NATIVE-TEST')
try:
    hypr('keyword','monitor','NOVA-NATIVE-TEST,1280x720@60,6000x0,1')
    hypr('dispatch','movecursor','6100 400')
    subprocess.run([str(Path(a.executable).resolve())],env=env,check=True)
finally:
    hypr('output','remove','NOVA-NATIVE-TEST')
