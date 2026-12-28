import re
import subprocess
import sys
import unittest
from pathlib import Path

from component_inventory import __version__

ROOT = Path(__file__).resolve().parent.parent


class ReleaseTests(unittest.TestCase):
    def check_tag(self, tag):
        script = ROOT / 'packaging' / 'check_tag.py'
        return subprocess.run([sys.executable, script, tag], capture_output=True, text=True)

    def test_tag_of_the_app_version_is_accepted(self):
        self.assertEqual(self.check_tag(f'v{__version__}').returncode, 0)

    def test_any_other_tag_is_refused_with_both_versions(self):
        for tag in ('v0.0.1', __version__, f'v{__version__}-beta', ''):
            with self.subTest(tag=tag):
                result = self.check_tag(tag)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(f'has the tag {tag}, but the app has version {__version__}', result.stderr)

    @unittest.skipUnless((ROOT / '.github').is_dir(), 'The source package has no workflows.')
    def test_workflows_only_add_files_to_a_release(self):
        workflows = {path.name: path.read_text(encoding='utf-8') for path in ROOT.glob('.github/workflows/*.yml')}
        self.assertIn('on:\n  release:\n    types: [published]\n', workflows['release.yml'])
        for name, text in workflows.items():
            with self.subTest(workflow=name):
                self.assertNotRegex(text, r'gh release|tags:|action-gh-release|create-release')
                changes = re.findall(r'--method (\w+) "\S*?/(releases\S*?)[?"]', text)
                allowed = {('DELETE', 'releases/assets/$old'), ('POST', 'releases/$RELEASE_ID/assets')}
                self.assertLessEqual(set(changes), allowed)
                self.assertEqual(len(changes), text.count('--method'))

    @unittest.skipUnless((ROOT / '.github').is_dir(), 'The source package has no workflows.')
    def test_main_only_changes_the_unstable_image(self):
        unstable = (ROOT / '.github/workflows/unstable.yml').read_text(encoding='utf-8')
        self.assertIn('on:\n  push:\n    branches: [main]\n\n', unstable)
        self.assertIn('  image:\n    needs: test\n', unstable)
        self.assertEqual(re.findall(r'--tag "(.+?)"', unstable), ['$IMAGE:unstable'])
        release = (ROOT / '.github/workflows/release.yml').read_text(encoding='utf-8')
        self.assertEqual(re.findall(r'--tag "(.+?)"', release), ['$IMAGE:${TAG#v}', '$IMAGE:latest'])


if __name__ == '__main__':
    unittest.main()
