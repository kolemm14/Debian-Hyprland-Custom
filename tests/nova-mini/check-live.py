#!/usr/bin/env python3
"""Opt-in real Hyprland checks. Moves the cursor and briefly opens the bar.
Run with a supervisor already running; this never starts a second Waybar.
"""
import argparse
import asyncio
import importlib.util
import json
from pathlib import Path
import subprocess

ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('mini',ROOT/'config/waybar/nova-mini/controller.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)


def hypr(*args):
    return subprocess.check_output(['hyprctl',*args],text=True)


def move(x,y): hypr('dispatch','movecursor',f'{x} {y}')


async def run(name):
    root=m.runtime_dir()
    original=json.loads(hypr('-j','cursorpos'))
    monitor=next(x for x in json.loads(hypr('-j','monitors')) if x['name']==name)
    x,y=monitor['x'],monitor['y']; width=round(monitor['width']/monitor['scale'])
    async def state(): return await m.module_request(root,name,'status',True)
    async def wait(seconds): await asyncio.sleep(seconds)
    async def send(cmd): await m.module_request(root,name,cmd)
    try:
        move(x+width//2,y+250)
        await send('mini'); await wait(9)
        assert (await state())['hidden'] is True,await state()
        def reserved():
            return next(v['reserved'][1] for v in json.loads(hypr('-j','monitors')) if v['name']==name)
        assert reserved()==0,reserved()
        print('PASS hidden at rest, window space released',flush=True)
        move(x+width//2,y);await wait(.9)
        assert not (await state())['hidden'] and not (await state())['open'],await state()
        assert reserved()==0
        await wait(3)
        assert not (await state())['hidden']
        print('PASS top edge reveals mini and pointer keeps it visible',flush=True)
        await send('open');await wait(.9)
        assert (await state())['open'] and reserved()==0
        move(x+width//2,y+250);await wait(2)
        assert (await state())['pending']
        move(x+width//2,y);await wait(.3)
        assert not (await state())['pending']
        move(x+width//2,y+250);await wait(5)
        current=await state()
        assert not current['open'] and not current['hidden'],current
        assert reserved()==0
        await wait(3)
        assert (await state())['hidden'] and reserved()==0
        print('PASS full -> mini -> liquid retraction, cancellation and zero reservation',flush=True)
        await send('hold live-menu');await wait(3.5)
        assert (await state())['open'] and not (await state())['hidden']
        await send('release live-menu');await wait(9)
        assert (await state())['hidden']
        print('PASS menu hold/release preserves the sequence',flush=True)
        await send('always');await wait(9)
        assert (await state())['open'] and not (await state())['hidden'] and reserved()>=52
        await send('mini');await wait(9)
        assert (await state())['hidden'] and reserved()==0
        print('PASS always-visible and return to auto-hide',flush=True)

    finally:
        await send('release live-menu');await send('mini')
        move(original['x'],original['y'])


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',required=True)
    asyncio.run(run(p.parse_args().output))
