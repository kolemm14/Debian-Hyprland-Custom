#!/usr/bin/env python3
"""Real Waybar smoke test + repeatable microbenchmark in an ISOLATED compositor.
Requires --runtime explicitly: never selects the user's active compositor.
Creates only its own Waybar and temporary files. Moves the nested pointer.
"""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time


def run(args):
    runtime=Path(args.runtime).resolve()
    if str(runtime)==os.environ.get('XDG_RUNTIME_DIR'):
        raise SystemExit('Use a separate nested compositor runtime, not the desktop runtime.')
    instances=[p for p in (runtime/'hypr').iterdir() if (p/'.socket.sock').exists()]
    assert len(instances)==1, 'Expected exactly one isolated Hyprland'
    env=dict(os.environ,XDG_RUNTIME_DIR=str(runtime),HYPRLAND_INSTANCE_SIGNATURE=instances[0].name,
             WAYLAND_DISPLAY=next(p.name for p in runtime.glob('wayland-*') if not p.name.endswith('.lock')))
    def hypr(*command): return subprocess.check_output(['hyprctl',*command],env=env,text=True)
    monitors=json.loads(hypr('-j','monitors'))
    if args.virtual_output:
        assert all(m['name']!='NOVA-FLOW-TEST' for m in monitors)
        hypr('output','create','headless','NOVA-FLOW-TEST');args.virtual_env=env
        hypr('keyword','monitor','NOVA-FLOW-TEST,1280x720@60,4000x0,1')
        monitor=next(m for m in json.loads(hypr('-j','monitors')) if m['name']=='NOVA-FLOW-TEST')
    else: monitor=monitors[0]
    width=round(monitor['width']/monitor['scale'])
    def move(x,y): hypr('dispatch','movecursor',f'{monitor["x"]+x} {monitor["y"]+y}')
    with tempfile.TemporaryDirectory(prefix='nlf-') as directory:
        root=Path(directory); endpoint=root/'module.sock'
        config={'layer':'overlay','output':monitor['name'],'height':52,'exclusive':False,
                'modules-left':['custom/a','custom/b'],'modules-center':['clock'],
                'modules-right':['custom/c','custom/d'],'custom/a':{'format':'Apps'},
                'custom/b':{'format':'Workspaces'},'custom/c':{'format':'Volume'},
                'custom/d':{'format':'Session'},'clock':{'format':'{:%H:%M:%S}','interval':1,'tooltip':False}}
        (root/'config').write_text(json.dumps(config))
        (root/'style.css').write_text('window#waybar {background:transparent;} label {color:white; padding:5px;}')
        env.update(GTK_MODULES=str(Path(args.module).resolve()),NOVA_MINI_SOCKET=str(endpoint),
                   NOVA_MINI_DELAY='400',NOVA_MINI_HIDE_DELAY='300',NOVA_LIQUID_FPS=str(args.fps))
        log=(root/'log').open('w')
        proc=subprocess.Popen(['waybar','-c',str(root/'config'),'-s',str(root/'style.css')],env=env,stdout=log,stderr=log)
        sock=socket.socket(socket.AF_UNIX,socket.SOCK_DGRAM);sock.bind(str(root/'reply'));sock.settimeout(1)
        def send(command): sock.sendto(command.encode(),str(endpoint))
        def status(): send('status');return json.loads(sock.recv(4096))
        def wait(predicate,timeout=4):
            until=time.monotonic()+timeout
            while time.monotonic()<until:
                value=status()
                if predicate(value):
                    if args.baseline: time.sleep(.25)  # old status reports target before its fade settles
                    return value
                time.sleep(.02)
            raise AssertionError(value)
        def sample():
            stat=Path(f'/proc/{proc.pid}/stat').read_text().split()
            return {'cpu':(int(stat[13])+int(stat[14]))/os.sysconf('SC_CLK_TCK'),
                    'rss_kib':int(stat[23])*os.sysconf('SC_PAGE_SIZE')//1024}
        def hidden(s):
            # Parent pointer motion may enter the nested window between requests.
            # These phases explicitly test inactivity outside Nova.
            if s.get('pointer'): move(width//2,150)
            return s['hidden'] and not s.get('animating',False)
        try:
            until=time.monotonic()+5
            while not endpoint.exists() and time.monotonic()<until: time.sleep(.02)
            wait(lambda s:s['ready']);move(width//2,150);wait(hidden)
            before=sample();initial=status();time.sleep(2);after=sample();idle=status()
            if not args.baseline: assert initial['frames']==idle['frames']
            result={'fps_limit':args.fps,'idle_seconds':2,'idle_cpu_seconds':after['cpu']-before['cpu'],
                    'idle_rss_kib':after['rss_kib']}
            if not args.baseline:
                # Hover -> drop -> compact. No application window reservation.
                move(width//2,0);compact=wait(lambda s:not s['hidden'] and not s['open'] and not s.get('animating',False))
                if not args.baseline:
                    assert compact['state']=='MINI_BAR'
                    assert next(m for m in json.loads(hypr('-j','monitors')) if m['name']==monitor['name'])['reserved']==[0,0,0,0]
                move(width//2,150);wait(hidden)
                # Fullscreen auto-reveal gate, deliberate reveal and menu lock.
                if not args.baseline:
                    send('fullscreen 1');move(width//2,0);time.sleep(.5);assert status()['state']=='HIDDEN'
                    send('open');wait(lambda s:s['state']=='NOVA_FULL')
                    send('hold menu');move(width//2,150);time.sleep(.6);assert status()['open']
                    send('release menu');send('fullscreen 0');wait(hidden)
                # Reverse collapse halfway through, keeping the process/modules alive.
                send('hold reverse');wait(lambda s:s['open'] and not s.get('animating',False))
                send('release reverse');time.sleep(.5);send('hold reverse')
                wait(lambda s:s['open'] and not s.get('animating',False));send('release reverse');wait(hidden)
            begin=sample();t0=time.monotonic();initial_animation=status();frames0=initial_animation.get('frames',0)
            memory_samples=[]
            for _ in range(args.cycles):
                send('hold benchmark');wait(lambda s:s['open'] and not s.get('animating',False))
                send('release benchmark');wait(hidden);memory_samples.append(sample()['rss_kib'])
            end=sample();elapsed=time.monotonic()-t0;last_animation=status()
            active_us=last_animation.get('animation_us',0)-initial_animation.get('animation_us',0)
            result.update(cycles=args.cycles,elapsed_seconds=elapsed,cpu_seconds=end['cpu']-begin['cpu'],
                          cpu_one_core_percent=100*(end['cpu']-begin['cpu'])/elapsed,
                          rss_before_kib=begin['rss_kib'],rss_after_kib=end['rss_kib'],
                          frames=last_animation.get('frames',0)-frames0,rss_samples_kib=memory_samples,
                          animation_callback_fps=(last_animation.get('frames',0)-frames0)*1e6/active_us if active_us else None)
            print(json.dumps(result,indent=2),flush=True)
            if args.result: Path(args.result).write_text(json.dumps(result,indent=2)+'\n')
        finally:
            proc.terminate()
            try: proc.wait(3)
            except subprocess.TimeoutExpired: proc.kill();proc.wait()
            sock.close();log.close()
            text=(root/'log').read_text()
            assert 'CRITICAL' not in text and 'assertion' not in text,text

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--runtime',required=True);parser.add_argument('--module',required=True)
    parser.add_argument('--cycles',type=int,default=5);parser.add_argument('--fps',type=int,default=30)
    parser.add_argument('--baseline',action='store_true');parser.add_argument('--result')
    parser.add_argument('--virtual-output',action='store_true',help='Use an unoccluded headless output in the test compositor')
    args=parser.parse_args()
    try: run(args)
    finally:
        if hasattr(args,'virtual_env'):
            subprocess.run(['hyprctl','output','remove','NOVA-FLOW-TEST'],env=args.virtual_env,check=True)
