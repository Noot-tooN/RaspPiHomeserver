import importlib.util
from pathlib import Path
import unittest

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
        from unittest.mock import call, patch

        with patch.object(cache, 'run', side_effect=[
            'panel\ndata', 'spotify\nlibc\ndata', '', '{"panel":{"narSize":1},"data":{"narSize":1},"spotify":{"narSize":1}}',
        ]) as run:
            self.assertEqual(cache.publication_paths('panel', 'spotify'), {'panel', 'data', 'spotify'})
            self.assertIn(call('nix', 'path-info', '--store', 'https://cache.nixos.org', 'libc'), run.mock_calls)
            run.assert_called_with('nix', 'path-info', '--json', 'data', 'panel', 'spotify')

    def test_reject_oversized_receiver(self):
        from unittest.mock import patch

        with patch.object(cache, 'run', side_effect=[
            'panel', 'spotify', '[{"narSize":1},{"narSize":33554432}]',
        ]):
            with self.assertRaises(RuntimeError):
                cache.publication_paths('panel', 'spotify')
