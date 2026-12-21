import importlib.util
from pathlib import Path
import unittest
from unittest.mock import call, patch

spec = importlib.util.spec_from_file_location('cache', Path(__file__).parents[1] / 'scripts/publish_cache.py')
cache = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cache)


class CacheTests(unittest.TestCase):
    def test_transport_rewrite_preserves_signed_fields(self):
        text = 'StorePath: /nix/store/hash-app\nURL: nar/abc.nar.xz\nNarHash: sha256:abc\nNarSize: 42\nReferences: \nSig: key:signature\n'
        result, name = cache.flatten_narinfo(text)
        self.assertEqual(name, 'abc.nar.xz')
        self.assertEqual(result.replace('URL: abc.nar.xz', 'URL: nar/abc.nar.xz'), text)

    def test_reject_unexpected_archive_paths(self):
        for url in ('https://example.com/secret', '../secret', 'nar/../secret', 'nar/file.txt'):
            with self.assertRaises(ValueError):
                cache.flatten_narinfo('URL: ' + url)

    def test_only_publish_receiver_and_panel_closure(self):
        with patch.object(cache, 'run', side_effect=[
            'panel\ndata', 'spotify\nlibc\ndata', '', '{"panel":{"narSize":1},"data":{"narSize":1},"spotify":{"narSize":1}}',
        ]) as run:
            self.assertEqual(cache.publication_paths('panel', 'spotify'), {'panel', 'data', 'spotify'})
            self.assertIn(call('nix', 'path-info', '--store', 'https://cache.nixos.org', 'libc'), run.mock_calls)
            run.assert_called_with('nix', 'path-info', '--json', 'data', 'panel', 'spotify')

    def test_reject_oversized_receiver(self):
        with patch.object(cache, 'run', side_effect=[
            'panel', 'spotify', '[{"narSize":1},{"narSize":33554432}]',
        ]):
            with self.assertRaises(RuntimeError):
                cache.publication_paths('panel', 'spotify')

    @patch.object(cache.time, 'sleep')
    @patch.object(cache, 'run')
    def test_verify_retries_with_fresh_metadata(self, run, sleep):
        run.side_effect = [cache.subprocess.CalledProcessError(1, 'nix'), '']
        cache.verify_outputs(Path('/tmp'), ['panel', 'spotify'], 'test-public-key')
        sleep.assert_called_once_with(5)
        first, second = run.call_args_list
        self.assertEqual(first.args, second.args)
        self.assertEqual(second.args[-2:], ('panel', 'spotify'))
        self.assertNotEqual(first.kwargs['env']['XDG_CACHE_HOME'], second.kwargs['env']['XDG_CACHE_HOME'])

    @patch.object(cache.time, 'sleep')
    @patch.object(cache, 'run')
    def test_verify_still_fails_after_retries(self, run, sleep):
        run.side_effect = cache.subprocess.CalledProcessError(1, 'nix')
        with self.assertRaises(cache.subprocess.CalledProcessError):
            cache.verify_outputs(Path('/tmp'), ['panel'], 'test-public-key')
        self.assertEqual(run.call_count, 5)
