"""The documentation: its links lead somewhere, its pictures are there, and it names every tool of the agents."""

import re
import unittest
from pathlib import Path

from component_inventory.agent_tools import TOOLS

ROOT = Path(__file__).resolve().parents[1]
PAGES = [ROOT / 'README.md', *sorted((ROOT / 'docs').glob('*.md'))]
LINK = re.compile(r'!?\[[^\]]*\]\(([^)\s]+)\)|<img src="([^"]+)"')


def slug(heading):
    """The anchor that GitHub gives a heading."""
    text = re.sub(r'[*`]', '', heading.strip().lower())
    return re.sub(r'[^\w\- ]', '', text).replace(' ', '-')


def anchors(page):
    text = re.sub(r'```.*?```', '', page.read_text(encoding='utf-8'), flags=re.S)
    return {slug(line.lstrip('#')) for line in text.splitlines() if line.startswith('#')}


class DocumentationTests(unittest.TestCase):
    def test_every_link_and_picture_leads_somewhere(self):
        problems = []
        for page in PAGES:
            text = re.sub(r'```.*?```', '', page.read_text(encoding='utf-8'), flags=re.S)
            for match in LINK.finditer(text):
                target = match[1] or match[2]
                if re.match(r'[a-z]+:', target):
                    continue
                path, _, anchor = target.partition('#')
                found = (page.parent / path).resolve() if path else page
                if not found.exists():
                    problems.append(f'{page.name}: {target} is missing')
                elif anchor and found.suffix == '.md' and anchor not in anchors(found):
                    problems.append(f'{page.name}: {target} has no such heading')
        self.assertEqual(problems, [])

    def test_every_screenshot_is_shown_somewhere(self):
        shown = ' '.join(page.read_text(encoding='utf-8') for page in PAGES)
        unused = [path.name for path in (ROOT / 'docs' / 'screenshots').glob('*.png') if path.name not in shown]
        self.assertEqual(unused, [])

    def test_the_agents_page_names_every_tool(self):
        text = (ROOT / 'docs' / 'agents.md').read_text(encoding='utf-8')
        self.assertEqual([name for name in TOOLS if f'`{name}`' not in text], [])


if __name__ == '__main__':
    unittest.main()
