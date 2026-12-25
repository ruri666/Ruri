from pathlib import Path
import sys
import json
import tempfile
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from page_run import INPUT_BUDGET, PROMPT, build_prompt, summarize
from chat_settings import write_settings
from settings_ui import create_settings_server


class PageRunTests(unittest.TestCase):
    def test_overdue_schedule_runs_without_a_browser_and_persists_next_due(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'settings.json'
            target = str(Path(directory) / 'persona')
            now = 10000
            write_settings({'sources': ['software'], 'interval_minutes': 15,
                            'scheduled_run': {'root': target, 'due_at': now - 3600}}, path)
            finished = threading.Event()

            def run(settings, progress, **kwargs):
                self.assertEqual(settings['sources'], ['software'])
                self.assertEqual(kwargs['expected_root'], target)
                self.assertEqual(json.loads(path.read_text(encoding='utf-8'))['scheduled_run']['due_at'], now + 900)
                finished.set()
                return {}

            with patch('settings_ui.discover_target', return_value={'root': target}), patch('settings_ui.run_from_page', side_effect=run) as worker:
                for _ in range(2):
                    with create_settings_server(path, clock=lambda: now) as server:
                        thread = threading.Thread(target=server.serve_forever, kwargs={'poll_interval': 0.01}, daemon=True)
                        thread.start()
                        try:
                            self.assertTrue(finished.wait(3))
                            if hasattr(server, 'schedule_thread'):
                                server.schedule_thread.join(timeout=0.05)
                        finally:
                            server.shutdown()
                            thread.join()
                self.assertEqual(worker.call_count, 1)

    def test_phone_and_browser_evidence_remain_in_bounded_model_input(self):
        prepared = {'existing_memory_for_deduplication': '过去的偏好' * 500, 'observations': [
            {'id': f'software-{i}', 'kind': 'software', 'name': f'独立应用{i}' * 20, 'selected_source': 'software'}
            for i in range(200)
        ] + [
            {'id': 'edge-evidence', 'kind': 'browsing', 'name': 'Music theory', 'selected_source': 'edge'},
            {'id': 'phone-evidence', 'kind': 'android-package', 'name': 'Music app', 'selected_source': 'android.apps'},
        ]}
        payload, identities = build_prompt(prepared)
        rows = json.loads(payload)['observations']
        self.assertLessEqual(len(PROMPT) + len(payload), INPUT_BUDGET)
        self.assertIn('edge-evidence', identities.values())
        self.assertIn('phone-evidence', identities.values())
        self.assertEqual({row['id'] for row in rows}, set(identities))
        self.assertNotIn('edge-evidence', payload)

    def test_named_game_survives_broad_summary_and_repeat_collection(self):
        game = {'id': 'shortcut', 'kind': 'software', 'name': '白银之城', 'selected_source': 'software',
                'desktop': True, 'installed': True, 'install_id': 'registry'}
        prepared = {'observations': [game], 'existing_preferences': ['用户对游戏感兴趣。']}
        with patch('page_run.summarize_batch', return_value=([], {'games': ['shortcut']})):
            entries, _ = summarize(prepared, 'fixture')
            self.assertEqual(entries[0]['text'], '用户电脑上安装了游戏《白银之城》。')
            self.assertEqual(entries[0]['sources'], ['shortcut', 'registry'])
            prepared['existing_preferences'].append(entries[0]['text'])
            self.assertEqual(summarize(prepared, 'fixture')[0], [])

    def test_empty_evidence_skips_model_entirely(self):
        with patch('page_run.subprocess.run') as invoke:
            entries, usage = summarize({'existing_memory_for_deduplication': '', 'observations': []}, 'gpt-6-luna')
        self.assertEqual(entries, [])
        self.assertFalse(usage['model_called'])
        invoke.assert_not_called()

    def test_batches_cover_tail_and_reconcile_across_sources(self):
        observations = [
            {'id': str(i), 'kind': 'software', 'name': 'Music tool ' + str(i) + 'x' * 110,
             'selected_source': 'software'} for i in range(90)
        ]
        observations.append({'id': 'chat', 'kind': 'user-message', 'name': '本人发言', 'selected_source': 'qq'})
        seen = []

        def batch(prompt, identities, model, **kwargs):
            seen.extend(identities.values())
            entries = []
            if '0' in identities.values():
                entries.append(dict(text='喜欢音乐', sources=['0'], replaces=[], confidence='medium'))
            if 'chat' in identities.values():
                self.assertIn('喜欢音乐', json.loads(prompt)['existing_preferences'].values())
                entries.append(dict(text='喜欢制作音乐', sources=['chat'], replaces=['喜欢音乐'], confidence='high'))
            return entries, {'sent_observations': len(identities)}

        with patch('page_run.summarize_batch', side_effect=batch):
            entries, usage = summarize({'observations': observations}, 'fixture')
        self.assertCountEqual(seen, [item['id'] for item in observations])
        self.assertGreater(usage['batches'], 2)
        self.assertEqual(usage['sent_source_counts'], {'software': 90, 'qq': 1})
        self.assertEqual([item['text'] for item in entries], ['喜欢制作音乐'])
        self.assertEqual(entries[0]['sources'], ['chat', '0'])
        self.assertEqual(entries[0]['replaces'], [])
