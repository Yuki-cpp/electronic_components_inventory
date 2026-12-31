"""Tags, favorites and parts that need a review."""

from helpers import AppTestCase


class MarkTests(AppTestCase):
    def setUp(self):
        super().setUp()
        for part in ('A', 'B', 'C'):
            self.add_part(part)

    def mark(self, part, status=None, **form):
        return self.call('PUT', 'part/marks', status, form, id=part)

    def test_a_part_gets_tags_and_is_found_by_them(self):
        shown = self.mark('A', tags=['Audio', ' robot  arm ', 'audio', ''])['part']
        self.assertEqual(shown['tags'], ['Audio', 'robot arm'])
        self.mark('B', tags=['audio'])
        self.assertEqual(self.listed(tag='AUDIO'), ['A', 'B'])
        self.assertEqual(self.listed(q='robot arm'), [])
        self.assertEqual(self.listed(q='audio'), ['A', 'B'])
        self.assertEqual(self.get('tags')['tags'], [{'tag': 'Audio', 'parts': 2}, {'tag': 'robot arm', 'parts': 1}])
        self.assertIn('at most 40', self.mark('A', 400, tags=['x' * 41])['error'])
        self.assertIn('at most 20', self.mark('A', 400, tags=[str(number) for number in range(21)])['error'])
        filters = self.get('parts', tag='audio')['filters']
        self.assertIn(['Tag', 'audio'], filters)

    def test_favorites_and_reviews_are_marked_and_filtered(self):
        self.mark('A', is_favorite=True)
        self.mark('B', needs_review=True)
        self.assertEqual(self.listed(favorite='yes'), ['A'])
        self.assertEqual(self.listed(review='yes'), ['B'])
        self.assertTrue(self.part('A')['is_favorite'])
        # What is left out stays.
        self.mark('A', tags=['x'])
        self.assertTrue(self.part('A')['is_favorite'])
        self.mark('B', needs_review=False)
        self.assertEqual(self.listed(review='yes'), [])

    def test_ticked_parts_get_a_tag_or_a_mark_together(self):
        self.post('parts/change', {'ids': ['A', 'C'], 'action': 'tag', 'value': 'Kit'})
        self.assertEqual(self.listed(tag='kit'), ['A', 'C'])
        self.post('parts/change', {'ids': ['A'], 'action': 'untag', 'value': 'kit'})
        self.assertEqual(self.listed(tag='kit'), ['C'])
        self.post('parts/change', {'ids': ['B', 'C'], 'action': 'review'})
        self.assertEqual(self.listed(review='yes'), ['B', 'C'])
        self.post('parts/change', {'ids': ['B'], 'action': 'reviewed'})
        self.post('parts/change', {'ids': ['C'], 'action': 'favorite'})
        self.assertEqual((self.listed(review='yes'), self.listed(favorite='yes')), (['C'], ['C']))
        self.assertIn('Enter the tag', self.refused('POST', 'parts/change', {'ids': ['A'], 'action': 'tag'}))

    def test_tags_stay_with_a_deleted_part_and_a_renamed_one(self):
        self.mark('A', tags=['keep'])
        deleted = self.delete('part', id='A')['deleted']
        self.assertEqual(self.listed(tag='keep'), [])
        self.post('deleted/restore', {'ids': deleted})
        self.assertEqual(self.listed(tag='keep'), ['A'])
        self.call(
            'PUT',
            'part',
            data={'id': 'A2', 'component_type': 'Others', 'description': 'Part A', 'quantity': '4'},
            id='A',
        )
        self.assertEqual(self.listed(tag='keep'), ['A2'])


class AgentMarkTests(AppTestCase):
    def test_agents_see_and_filter_by_the_marks(self):
        from component_inventory.agent_tools import call_tool

        self.add_part('A')
        self.add_part('B')
        self.call('PUT', 'part/marks', data={'tags': ['audio'], 'needs_review': True}, id='A')
        with self.app.test_request_context():
            agent = {'can_change_stock': False, 'name': 'Test'}
            found = call_tool('search_parts', {'tag': 'audio'}, agent)
            self.assertEqual([part['id'] for part in found['parts']], ['A'])
            self.assertEqual((found['parts'][0]['tags'], found['parts'][0]['needs_review']), (['audio'], True))
            self.assertEqual(call_tool('search_parts', {'only_to_review': True}, agent)['total'], 1)

    def test_agents_tag_parts_and_ask_for_a_review_but_cannot_end_one(self):
        from component_inventory.agent_tools import ToolError, call_tool

        self.add_part('A')
        self.call('PUT', 'part/marks', data={'tags': ['Audio', 'old'], 'is_favorite': True}, id='A')
        with self.app.test_request_context():
            agent = {'can_change_stock': False, 'name': 'Test'}
            done = call_tool('tag_part', {'part': 'A', 'add_tags': ['power', 'audio'], 'remove_tags': ['OLD']}, agent)
            self.assertEqual(done['tags'], ['Audio', 'power'])
            self.assertFalse(done['needs_review'])
            self.assertTrue(call_tool('tag_part', {'part': 'A', 'needs_review': True}, agent)['needs_review'])
            with self.assertRaisesRegex(ToolError, 'Only the user'):
                call_tool('tag_part', {'part': 'A', 'needs_review': False}, agent)
            with self.assertRaisesRegex(ToolError, 'at most'):
                call_tool('tag_part', {'part': 'A', 'add_tags': ['x' * 41]}, agent)
        part = self.part('A')
        self.assertEqual((part['tags'], part['needs_review'], part['is_favorite']), (['Audio', 'power'], True, True))
