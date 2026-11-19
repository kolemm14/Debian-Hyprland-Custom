"""No desktop required: settings, exact module preservation, menu ownership and lifecycle."""
import asyncio
import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, Mock, patch

ROOT = Path(__file__).resolve().parents[2]
MODULE = ROOT / 'config/waybar/nova-mini/controller.py'
spec = importlib.util.spec_from_file_location('nova_mini', MODULE)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class Configuration(unittest.TestCase):
    def test_defaults_and_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'settings.json'
            path.write_text('{}')
            config = m.read_settings(path)
            self.assertTrue(config['enabled'])
            self.assertEqual(config['collapse_delay_ms'], 3000)
            for name, value in [('enabled','true'), ('band_height',0), ('notch_width',True),
                                ('transition_ms',-1), ('shortcut','x\ny,z'), ('menu_classes','x')]:
                path.write_text(json.dumps({name:value}))
                with self.assertRaises(ValueError): m.read_settings(path)

    def test_modules_actions_and_includes_preserved(self):
        templates = json.loads((ROOT / 'config/waybar/configs/[Deblestia] Nova 2').read_text())
        baseline = copy.deepcopy(templates)
        for name, index in [('eDP-1',0), ('HDMI-A-1',1), ('DP-7',1)]:
            result = m.config_for_output(templates, name)
            self.assertEqual(result['output'],name)
            for key, value in templates[index].items():
                if key not in ('output','exclusive','ipc'): self.assertEqual(result[key],value,key)
        self.assertEqual(templates,baseline)

    def test_menu_owners_are_per_output_and_ignore_other_windows(self):
        monitors=[{'id':0,'name':'eDP-1'},{'id':2,'name':'DP-1'}]
        layers={'DP-1':{'levels':{'3':[{'namespace':'rofi','address':'abc'},
            {'namespace':'notifications','address':'ignored'}]}}}
        clients=[{'class':'deblestia-bar-media','address':'def','monitor':0},
                 {'class':'kitty','address':'ignored','monitor':2}]
        self.assertEqual(m.menu_owners(layers,clients,monitors,m.DEFAULTS),
                         {'layer:abc':'DP-1','window:def':'eDP-1'})


class Lifecycle(unittest.IsolatedAsyncioTestCase):
    async def test_exit_recovery_is_bounded_and_stops_with_controller(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(m,'runtime_dir',return_value=Path(directory)):
            c=m.Controller(MODULE.parent/'settings.json',MODULE.parent.parent,Path('/module.so'))
            with patch.object(m.asyncio, 'sleep', new_callable=AsyncMock) as delay:
                for attempt in range(3):
                    child=Mock(wait=AsyncMock(return_value=-11))
                    c.children['eDP-1']=child
                    c.dirty.clear()
                    await c.watch('eDP-1', child)
                    self.assertTrue(c.dirty.is_set())
                    self.assertNotIn('eDP-1', c.failed_outputs)
                    delay.assert_awaited_with(2 ** attempt)
                child=Mock(wait=AsyncMock(return_value=1))
                c.children['eDP-1']=child
                c.dirty.clear()
                await c.watch('eDP-1', child)
                self.assertFalse(c.dirty.is_set())
                self.assertIn('eDP-1', c.failed_outputs)
                self.assertEqual(delay.await_count, 3)
                c.stopping.set()
                c.children['DP-1']=child
                await c.watch('DP-1', child)
                self.assertEqual(delay.await_count, 3)

    async def test_intentional_removal_does_not_restart(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(m,'runtime_dir',return_value=Path(directory)):
            c=m.Controller(MODULE.parent/'settings.json',MODULE.parent.parent,Path('/module.so'))
            await c.watch('eDP-1', Mock(wait=AsyncMock(return_value=0)))
            self.assertFalse(c.dirty.is_set())
            self.assertFalse(c.restart_counts)

    async def test_hotplug_no_duplicates_scale_change_and_menu_movement(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(m,'runtime_dir',return_value=Path(directory)):
            controller=m.Controller(MODULE.parent/'settings.json',MODULE.parent.parent,Path('/module.so'))
            monitors=[{'id':0,'name':'eDP-1','scale':1}]
            layers={}
            async def query(kind): return {'monitors':monitors,'layers':layers,'clients':[]}[kind]
            async def launch(monitor): controller.children[monitor['name']]=object()
            async def remove(name): controller.children.pop(name,None)
            controller.launch=AsyncMock(side_effect=launch)
            controller.remove=AsyncMock(side_effect=remove)
            with patch.object(m,'hypr_json',side_effect=query), patch.object(m,'module_request',new_callable=AsyncMock) as send:
                await controller.reconcile(); await controller.reconcile()
                self.assertEqual(controller.launch.await_count,1)
                monitors.append({'id':1,'name':'DP-1','scale':2})
                await controller.reconcile()
                self.assertEqual(controller.launch.await_count,2)
                monitors[1]['scale']=1.5
                await controller.reconcile()
                self.assertEqual(controller.launch.await_count,2)
                layers['DP-1']={'levels':{'3':[{'namespace':'rofi','address':'123'}]}}
                await controller.reconcile()
                self.assertEqual(send.await_args.args[1:],('DP-1','hold layer:123'))
                layers.clear(); await controller.reconcile()
                self.assertEqual(send.await_args.args[1:],('DP-1','release layer:123'))
                monitors.pop(); await controller.reconcile()
                controller.remove.assert_awaited_once_with('DP-1')
                self.assertEqual(list(controller.children),['eDP-1'])

    async def test_failed_output_is_not_relaunched_on_every_menu_event(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(m,'runtime_dir',return_value=Path(directory)):
            c=m.Controller(MODULE.parent/'settings.json',MODULE.parent.parent,Path('/module.so'))
            c.failed_outputs.add('eDP-1'); c.launch=AsyncMock()
            async def query(kind): return [{'id':0,'name':'eDP-1'}] if kind=='monitors' else {} if kind=='layers' else []
            with patch.object(m,'hypr_json',side_effect=query): await c.reconcile()
            c.launch.assert_not_awaited()


if __name__=='__main__': unittest.main()
