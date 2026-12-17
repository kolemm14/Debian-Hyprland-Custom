import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('controller',ROOT/'config/waybar/nova-mini/controller.py')
c=importlib.util.module_from_spec(spec);spec.loader.exec_module(c)
m=c.liquid_config

class LiquidConfiguration(unittest.TestCase):
    def test_nested_defaults_do_not_mutate(self):
        a=m.validate({'spring':{'overshoot_px':2}})
        self.assertEqual(a['spring']['overshoot_px'],2)
        self.assertEqual(m.DEFAULTS['spring']['overshoot_px'],4)
        self.assertEqual(a['animation']['expansion_duration_ms'],450)
    def test_invalid_values(self):
        for value in [None, [], {'enabled':1}, {'unknown':True},
                      {'spring':{'overshoot_px':7}}, {'inactivity':{'compact_to_hidden_ms':-1}},
                      {'performance':{'profile':'fast'}}, {'performance':{'idle_rendering':True}},
                      {'appearance':{'accent_color':'$(command)'}}, {'activation':{'edge_size_px':True}}]:
            with self.subTest(value=value), self.assertRaises(ValueError): m.validate(value)
    def test_legacy_timings_remain_effective_without_rewriting(self):
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)/'settings.json';raw='{"transition_ms": 111, "hide_delay_ms": 987}'
            p.write_text(raw);value=c.read_settings(p)
            self.assertEqual(p.read_text(),raw)
            self.assertEqual(value['nova_liquid_flow']['animation']['appearance_duration_ms'],111)
            self.assertEqual(value['nova_liquid_flow']['inactivity']['compact_to_hidden_ms'],987)
            p.write_text(json.dumps({'hide_delay_ms':987,'nova_liquid_flow':{'inactivity':{'compact_to_hidden_ms':2000}}}))
            self.assertEqual(c.read_settings(p)['nova_liquid_flow']['inactivity']['compact_to_hidden_ms'],2000)
    def test_profiles_and_reduced_motion(self):
        intel={'cpu_count':8,'memory_mb':16000,'gpu_vendors':['0x8086']}
        discrete={'cpu_count':8,'memory_mb':16000,'gpu_vendors':['0x1002']}
        self.assertEqual(m.choose_profile('auto',intel),'eco')
        self.assertEqual(m.choose_profile('auto',discrete),'balanced')
        config=m.validate({});self.assertEqual(m.environment(config,intel)['NOVA_LIQUID_FPS'],'30')
        config['performance'].update(profile='quality',reduced_motion='always')
        env=m.environment(config,intel);self.assertEqual(env['NOVA_LIQUID_FPS'],'144')
        self.assertEqual(env['NOVA_LIQUID_REDUCED'],'1')
    def test_eight_digit_accent_is_converted_for_gtk3(self):
        config=m.validate({'appearance':{'accent_color':'#FF000080'}})
        self.assertEqual(m.environment(config,{'cpu_count':2,'memory_mb':4000,'gpu_vendors':[]})['NOVA_LIQUID_ACCENT'],
                         'rgba(255,0,0,0.501961)')
    def test_compact_modules_validate_and_export(self):
        config=m.validate({'compact':{'modules':['clock','pulseaudio']}})
        self.assertEqual(m.environment(config,{'cpu_count':2,'memory_mb':4000,'gpu_vendors':[]})['NOVA_LIQUID_COMPACT_MODULES'], 'clock,pulseaudio')
        for modules in [[], ['clock','clock'], ['unknown'], [3]]:
            with self.assertRaises(ValueError):m.validate({'compact':{'modules':modules}})
    def test_compact_dimensions_are_independent_of_legacy_notch(self):
        config=m.validate({})
        self.assertEqual(config['compact']['modules'],['clock'])
        env=m.environment(config,{'cpu_count':2,'memory_mb':4000,'gpu_vendors':[]})
        self.assertEqual(env['NOVA_LIQUID_COMPACT_WIDTH'],'190')
        self.assertEqual(env['NOVA_LIQUID_COMPACT_HEIGHT'],'32')
        for values in [{'width_px':159},{'width_px':211},{'height_px':29},{'height_px':37}]:
            with self.assertRaises(ValueError):m.validate({'compact':values})
    def test_immersive_exceptions_do_not_block_ordinary_fullscreen(self):
        monitors=[{'id':0,'name':'a','activeWorkspace':{'id':1}}]
        client={'monitor':0,'workspace':{'id':1},'fullscreen':2}
        for app,title,blocked in [('code','Editor',False),('firefox','Documentation',False),
                                  ('vlc','Movie',True),('steam_app_730','Game',True),
                                  ('firefox','Video - YouTube',True),('gamescope','Game',True)]:
            with self.subTest(app=app,title=title):
                client.update({'class':app,'title':title})
                self.assertEqual(m.immersive_outputs(monitors,[client]),{'a'} if blocked else set())
        client['workspace']={'id':2}
        self.assertEqual(m.immersive_outputs(monitors,[client]),set())

    def test_fullscreen_only_visible_workspace_and_per_output(self):
        monitors=[{'id':0,'name':'a','activeWorkspace':{'id':1}}, {'id':1,'name':'b','activeWorkspace':{'id':2}}]
        client={'monitor':0,'workspace':{'id':1},'fullscreen':0}
        for mode,expected in [(0,set()),(1,set()),(2,{'a'}),(3,{'a'})]:
            client['fullscreen']=mode;self.assertEqual(m.fullscreen_outputs(monitors,[client]),expected)
        client['workspace']['id']=3;self.assertEqual(m.fullscreen_outputs(monitors,[client]),set())
        client.update(monitor=1,workspace={'id':2});self.assertEqual(m.fullscreen_outputs(monitors,[client]),{'b'})

if __name__=='__main__': unittest.main()
