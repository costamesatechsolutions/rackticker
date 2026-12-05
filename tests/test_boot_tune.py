import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

spec = importlib.util.spec_from_file_location('boot_tune', Path(__file__).resolve().parents[1] / 'deploy/rackticker-boot-tune.py')
tune = importlib.util.module_from_spec(spec)
sys.modules['boot_tune'] = tune   # dataclasses look their module up
spec.loader.exec_module(tune)

# Raspberry Pi OS Bookworm's stock config.txt, as on the rack Pi before tuning.
STOCK = """# For more options and information see
dtparam=audio=off
camera_auto_detect=1

# Enable DRM VC4 V3D driver
dtoverlay=vc4-kms-v3d
max_framebuffers=2
arm_64bit=1

[cm4]
otg_mode=1

[cm5]
dtoverlay=dwc2,dr_mode=host

[all]
"""
PI3A = dict(model='Raspberry Pi 3 Model A Plus Rev 1.1', mem_total_kb=425748, cma_total_kb=262144)


def facts(**changes):
    return tune.Facts(**{**PI3A, **changes})


class PlanTest(unittest.TestCase):
    def test_headless_512mb_pi_gets_64mb_and_keeps_everything_else(self):
        result = tune.plan(STOCK, facts())
        self.assertEqual(result.action, 'change')
        self.assertIn('dtoverlay=vc4-kms-v3d,cma-64\n', result.text)
        self.assertNotIn('dtoverlay=vc4-kms-v3d\n', result.text)
        self.assertEqual(result.text.replace(tune.COMMENT + '\n', '').replace(',cma-64', ''), STOCK)
        self.assertEqual(result.text.index(tune.COMMENT) + len(tune.COMMENT) + 1,
                         result.text.index('dtoverlay=vc4-kms-v3d,cma-64'))

    def test_running_again_changes_nothing(self):
        once = tune.plan(STOCK, facts()).text
        again = tune.plan(once, facts())
        self.assertEqual(again.action, 'tuned')
        self.assertIsNone(again.text)

    def test_other_overlay_parameters_and_comments_are_kept(self):
        text = STOCK.replace('dtoverlay=vc4-kms-v3d\n', 'dtoverlay=vc4-kms-v3d,noaudio  # mine\r\n')
        result = tune.plan(text, facts())
        self.assertIn('dtoverlay=vc4-kms-v3d,noaudio,cma-64  # mine\r\n', result.text)

    def test_owner_sizes_win(self):
        for text in [STOCK.replace('vc4-kms-v3d\n', 'vc4-kms-v3d,cma-128\n'),
                     STOCK.replace('vc4-kms-v3d\n', 'vc4-kms-v3d,cma-size=0x6000000\n'),
                     STOCK + 'dtparam=cma-96\n',
                     STOCK.replace('[cm4]\n', '[pi3]\ndtoverlay=vc4-kms-v3d,cma-128\n[cm4]\n')]:
            self.assertEqual(tune.plan(text, facts()).action, 'skip', text)
        self.assertEqual(tune.plan(STOCK, facts(cmdline='console=tty1 cma=128M rootwait')).action, 'skip')

    def test_a_comment_mentioning_cma_is_not_a_size(self):
        text = STOCK.replace('# Enable DRM', '# cma-128 was too big\n# Enable DRM')
        self.assertEqual(tune.plan(text, facts()).action, 'change')

    def test_boards_that_do_not_qualify_are_left_alone(self):
        for case in [dict(mem_total_kb=948304, model='Raspberry Pi 3 Model B Rev 1.2'),
                     dict(mem_total_kb=3884000, model='Raspberry Pi 4 Model B Rev 1.4'),
                     dict(model='Generic x86/64 desktop', mem_total_kb=400000),
                     dict(mem_total_kb=0),
                     dict(monitor=True), dict(desktop=True), dict(opted_out=True),
                     dict(overlay_documents_target=False)]:
            result = tune.plan(STOCK, facts(**case))
            self.assertEqual(result.action, 'skip', case)
            self.assertIsNone(result.text)

    def test_overlay_must_be_enabled_once_for_every_board(self):
        only_cm = STOCK.replace('# Enable DRM VC4 V3D driver\ndtoverlay=vc4-kms-v3d\n', '').replace(
            '[cm4]\n', '[cm4]\ndtoverlay=vc4-kms-v3d\n')
        self.assertEqual(tune.plan(only_cm, facts()).action, 'skip')
        twice = STOCK + 'dtoverlay=vc4-kms-v3d\n'
        self.assertEqual(tune.plan(twice, facts()).action, 'skip')
        fake_kms = STOCK.replace('vc4-kms-v3d', 'vc4-fkms-v3d')
        self.assertEqual(tune.plan(fake_kms, facts()).action, 'skip')
        under_all = STOCK.replace('# Enable DRM VC4 V3D driver\ndtoverlay=vc4-kms-v3d\n', '') + 'dtoverlay=vc4-kms-v3d\n'
        self.assertEqual(tune.plan(under_all, facts()).action, 'change')

    def test_restart_is_needed_until_the_kernel_reserves_64mb(self):
        self.assertTrue(tune.needs_reboot('change', facts(cma_total_kb=262144)))
        self.assertTrue(tune.needs_reboot('tuned', facts(cma_total_kb=262144)))
        self.assertFalse(tune.needs_reboot('tuned', facts(cma_total_kb=65536)))
        self.assertFalse(tune.needs_reboot('skip', facts(cma_total_kb=262144)))


class ApplyTest(unittest.TestCase):
    def run_tuner(self, folder, config, device):
        boot = Path(folder, 'boot')
        (boot / 'overlays').mkdir(parents=True, exist_ok=True)
        (boot / 'overlays' / 'vc4-kms-v3d.dtbo').write_bytes(b'')
        (boot / 'config.txt').write_text(config)
        status = Path(folder, 'data', 'reboot-required.json')
        status.parent.mkdir(exist_ok=True)
        with mock.patch.object(tune, 'gather', return_value=device), \
             mock.patch('builtins.print'):
            tune.main(['--boot-dir', str(boot), '--status', str(status),
                       '--backups', str(Path(folder, 'support'))])
        return boot / 'config.txt', status, Path(folder, 'support')

    def test_backs_up_writes_and_reports_restart_then_clears_it(self):
        with tempfile.TemporaryDirectory() as folder:
            config, status, support = self.run_tuner(folder, STOCK, facts())
            self.assertIn('vc4-kms-v3d,cma-64', config.read_text())
            backups = list(support.iterdir())
            self.assertEqual(len(backups), 1)
            self.assertEqual(backups[0].read_text(), STOCK)
            notice = json.loads(status.read_text())
            self.assertIn('Restart', notice['reason'])

            # Updated again before restarting: no second backup, notice kept.
            tuned = config.read_text()
            self.run_tuner(folder, tuned, facts())
            self.assertEqual(len(list(support.iterdir())), 1)
            self.assertTrue(status.exists())

            # After the restart the kernel reserves 64 MB: notice gone, file untouched.
            self.run_tuner(folder, tuned, facts(cma_total_kb=65536))
            self.assertFalse(status.exists())
            self.assertEqual(config.read_text(), tuned)

    def test_check_only_reports(self):
        with tempfile.TemporaryDirectory() as folder:
            boot = Path(folder)
            (boot / 'config.txt').write_text(STOCK)
            with mock.patch.object(tune, 'gather', return_value=facts()), mock.patch('builtins.print'):
                tune.main(['--check', '--boot-dir', str(boot), '--status', str(boot / 's.json'),
                           '--backups', str(boot / 'support')])
            self.assertEqual((boot / 'config.txt').read_text(), STOCK)
            self.assertFalse((boot / 's.json').exists())
            self.assertFalse((boot / 'support').exists())

    def test_never_fails_an_install(self):
        with mock.patch.object(tune, 'gather', side_effect=PermissionError('nope')), \
             mock.patch('builtins.print') as printed:
            self.assertEqual(tune.main(['--boot-dir', '/nonexistent']), 0)
        self.assertIn('left unchanged', printed.call_args[0][0])


class WebNoticeTest(unittest.TestCase):
    def test_notice_shows_only_during_the_boot_it_was_written_in(self):
        from app.web import software_api
        with tempfile.TemporaryDirectory() as folder:
            data = Path(folder)
            (data / 'config.json').write_text('{}')
            boot_id = data / 'boot_id'
            boot_id.write_text('abc\n')
            request = mock.Mock(app={'path': data / 'config.json'})
            with mock.patch.dict(software_api.KEYS, {'path': 'path'}), \
                 mock.patch.object(software_api, 'BOOT_ID', boot_id):
                self.assertIsNone(software_api.restart_needed(request))
                (data / 'reboot-required.json').write_text(json.dumps({'reason': 'Restart the Pi', 'boot_id': 'abc'}))
                self.assertEqual(software_api.restart_needed(request), 'Restart the Pi')
                boot_id.write_text('def\n')
                self.assertIsNone(software_api.restart_needed(request))


class InstallerWiringTest(unittest.TestCase):
    ROOT = Path(__file__).resolve().parents[1]

    def test_installer_and_bootstrap_run_the_tuner_without_failing_on_it(self):
        installer = (self.ROOT / 'deploy' / 'install-release.sh').read_text()
        self.assertIn('python3 -I "$root/staging/deploy/rackticker-boot-tune.py" || true', installer)
        bootstrap = (self.ROOT / 'tools' / 'bootstrap_matrix_pi.sh').read_text()
        self.assertIn('deploy/rackticker-boot-tune.py', bootstrap)
        self.assertLess(bootstrap.index('rackticker-boot-tune.py'), bootstrap.index('Reboot before deploying'))

    def test_journal_is_kept_on_the_card_without_wearing_it_out(self):
        installer = (self.ROOT / 'deploy' / 'install-release.sh').read_text()
        self.assertIn('Storage=persistent', installer)
        self.assertIn('SyncIntervalSec=2min', installer)
        # Before it reboots a hung Pi, the Wi-Fi guard forces the log onto the card itself.
        guard = (self.ROOT / 'deploy' / 'rackticker-wifi-guard.py').read_text()
        self.assertIn('--sync', guard)
        unit = (self.ROOT / 'deploy' / 'rackticker-wifi-guard.service').read_text()
        self.assertIn('LogLevelMax=notice', unit)
        self.assertIn('SyslogLevel=warning', unit)          # its own messages stay above the cut

    def test_pulse_logger_is_valid_installed_and_cannot_fail_a_boot(self):
        script = self.ROOT / 'deploy' / 'rackticker-pulse.sh'
        if os.name != 'nt':
            self.assertEqual(subprocess.run(['bash', '-n', str(script)]).returncode, 0)
        self.assertNotIn('set -e', script.read_text())
        unit = (self.ROOT / 'deploy' / 'rackticker-pulse.service').read_text()
        self.assertIn('/usr/local/lib/rackticker/pulse.sh', unit)
        self.assertIn('Restart=always', unit)
        installer = (self.ROOT / 'deploy' / 'install-release.sh').read_text()
        self.assertIn('/usr/local/lib/rackticker/pulse.sh', installer)
        self.assertIn('systemctl enable -q rackticker-pulse', installer)


if __name__ == '__main__':
    unittest.main()
