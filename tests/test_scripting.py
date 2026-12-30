"""The language of formulas and scripts, and what it refuses."""

import unittest

from component_inventory.scripting import (
    MAX_ITEMS,
    Builtin,
    Record,
    ScriptError,
    check_formula,
    check_script,
    evaluate_formula,
    nearest,
    run_script,
)


def formula(text, **names):
    return evaluate_formula(text, names)


class FormulaTests(unittest.TestCase):
    def test_arithmetic_follows_the_usual_rules(self):
        self.assertEqual(formula('1 + 2 * 3'), 7)
        self.assertEqual(formula('(5 - 2.1) / 0.02'), (5 - 2.1) / 0.02)
        self.assertEqual(formula('2 ** 10'), 1024)
        self.assertEqual(formula('7 // 2, 7 % 2'), [3, 1])
        self.assertEqual(formula('-x', x=3), -3)

    def test_records_are_read_with_dots_or_brackets(self):
        inputs = Record('inputs', {'VIN': Record('VIN', {'voltage': 5.0})})
        self.assertEqual(formula('inputs.VIN.voltage - 2', inputs=inputs), 3.0)
        self.assertEqual(formula("inputs['VIN'].voltage", inputs=inputs), 5.0)
        self.assertTrue(formula("'VIN' in inputs", inputs=inputs))

    def test_a_missing_part_of_a_record_says_what_there_is(self):
        inputs = Record('inputs', {'VIN': 1})
        with self.assertRaisesRegex(ScriptError, 'inputs has no VDD. It has VIN'):
            formula('inputs.VDD', inputs=inputs)

    def test_conditions_and_comparisons(self):
        self.assertEqual(formula('10 if v > 5 else 1', v=12), 10)
        self.assertTrue(formula('1 < x <= 3', x=3))
        self.assertTrue(formula('x is None', x=None))
        self.assertEqual(formula('a or b', a=0, b=4), 4)
        self.assertEqual(formula('not a and b', a=0, b=2), 2)

    def test_the_math_functions(self):
        self.assertAlmostEqual(formula('sqrt(16) + log10(1000) + log(e)'), 8)
        self.assertEqual(formula('max(1, 4, 2) + min([3, 5])'), 7)
        self.assertEqual(formula('clamp(12, 0, 10)'), 10)
        self.assertEqual(formula('round(3.14159, 2)'), 3.14)
        self.assertEqual(formula('ceil(2.1) + floor(2.9)'), 5)
        self.assertAlmostEqual(formula('parallel(10e3, 10e3)'), 5e3)

    def test_nearest_finds_preferred_values(self):
        self.assertEqual(nearest(145), 150)
        self.assertEqual(nearest(145, 'E24', 'down'), 130)
        self.assertEqual(nearest(4.6e3, 'E12'), 4.7e3)
        self.assertEqual(nearest(1000, 'E24', 'up'), 1000)
        self.assertEqual(nearest(0.95e-6, 'E6'), 1e-6)
        self.assertEqual(nearest(10.1e3, 'E96', 'up'), 10.2e3)
        self.assertEqual(formula("nearest(r, 'E12', 'up')", r=2.3e3), 2.7e3)

    def test_texts(self):
        self.assertEqual(formula("f'{v:.2f} V'", v=3.3333), '3.33 V')
        self.assertEqual(formula("'a' + str(1)"), 'a1')
        self.assertEqual(formula("f'{x}'", x=0.1 + 0.2), '0.3')

    def test_lists(self):
        self.assertEqual(formula('[x * 2 for x in range(4) if x > 0]'), [2, 4, 6])
        self.assertEqual(formula('sum(x for x in [1, 2, 3])'), 6)
        self.assertEqual(formula('[1, 2, 3][-1]'), 3)
        self.assertEqual(formula('[1, 2, 3][1:]'), [2, 3])
        self.assertEqual(formula("{'a': 1}['a']"), 1)
        self.assertEqual(formula('len([1, 2]) + len("abc")'), 5)

    def test_mistakes_have_plain_messages(self):
        for text, message in (
            ('1 / 0', 'Division by zero'),
            ('x + 1', 'There is no x'),
            ("'a' + 1", 'cannot be added'),
            ('[1][5]', 'no place 5'),
            ('sqrt(-1)', 'not negative'),
            ('(-8) ** 0.5', 'no such root'),
            ('max()', 'at least one number'),
            ('1 +', 'This is not a formula or script'),
        ):
            with self.subTest(text), self.assertRaisesRegex(ScriptError, message):
                formula(text)

    def test_check_formula_reads_without_running(self):
        self.assertIsNone(check_formula('a + b'))
        self.assertIn('two underscores', check_formula('__import__("os")'))
        self.assertIsNotNone(check_formula('lambda: 1'))


class SafetyTests(unittest.TestCase):
    """A script runs what the user or an agent wrote, so it must not reach anything else."""

    def refused(self, text, message='', run=run_script):
        with self.assertRaisesRegex(ScriptError, message):
            run(text, {})

    def test_nothing_can_be_imported(self):
        self.refused('import os', 'cannot import')
        self.refused('from os import path', 'cannot import')
        self.refused("__import__('os')", 'two underscores')
        self.refused("open('/etc/passwd')", 'There is no open')
        self.refused("eval('1')", 'There is no eval')
        self.refused("exec('x = 1')", 'There is no exec')
        self.refused('getattr(1, "real")', 'There is no getattr')
        self.refused('globals()', 'There is no globals')

    def test_attributes_of_python_objects_cannot_be_reached(self):
        self.refused('x = (1).__class__', 'underscore')
        self.refused('x = "".join', 'has no .join')
        self.refused('x = [].append', 'has no .append')
        self.refused('x = min.function', 'has no .function')
        self.refused('x = min._function', 'underscore')
        with self.assertRaisesRegex(ScriptError, 'has no ._items|underscore'):
            run_script('x = r._items', {'r': Record('r', {})})
        with self.assertRaisesRegex(ScriptError, 'has no __dict__|underscore'):
            run_script("x = r['__dict__']", {'r': Record('r', {})})

    def test_functions_classes_and_errors_are_not_part_of_it(self):
        self.refused('def f():\n    pass', 'cannot define functions')
        self.refused('f = lambda: 1', 'cannot define functions')
        self.refused('class A:\n    pass', 'cannot define classes')
        self.refused('try:\n    x = 1\nexcept:\n    pass', 'cannot catch errors')
        self.refused('with x:\n    pass', 'cannot use with')
        self.refused('del x', 'cannot delete')
        self.refused('x = [*a]', 'cannot use \\*')
        self.refused('f(**a)', '')
        self.refused('(x := 1)', 'separate line')

    def test_only_builtins_can_be_called(self):
        self.refused("x = 'abc'()", 'Only functions can be called|cannot be called')
        with self.assertRaisesRegex(ScriptError, 'cannot be called'):
            run_script('x = r()', {'r': Record('r', {})})

    def test_a_loop_that_never_ends_stops(self):
        with self.assertRaisesRegex(ScriptError, 'steps'):
            run_script('while True:\n    pass', {})
        with self.assertRaisesRegex(ScriptError, 'steps'):
            run_script('for i in range(10000):\n    for j in range(10000):\n        pass', {})

    def test_work_on_long_lists_counts_as_steps(self):
        self.refused('x = list_of = [1] * 9000\nfor i in range(2000):\n    y = sorted(x)', 'steps|more than')
        self.refused('x = [1] * 9000\nfor i in range(2000):\n    y = 5 in x', 'steps')

    def test_large_lists_and_texts_are_refused(self):
        self.refused(f"x = 'a' * {MAX_ITEMS + 1}", 'at most')
        self.refused(f'x = [0] * {MAX_ITEMS + 1}', 'at most')
        self.refused(f'x = range({MAX_ITEMS + 1})', 'at most')
        self.refused('x = [range(10000) for i in range(1000)]', 'more than')
        self.refused("x = 'a' * 9000\nfor i in range(100):\n    x = x[:9000] + x[:1000]", 'more than')

    def test_large_numbers_are_refused(self):
        self.refused('x = 10 ** 5000', 'too large')
        self.refused('x = 9.9e300 * 9.9e300', 'too large')
        self.refused('x = 2\nfor i in range(200):\n    x = x * x', 'too large')
        self.refused('x = 1e400', 'too large')

    def test_formats_cannot_make_long_texts(self):
        self.refused("x = f'{1:999999}'", 'simple format')
        self.refused("x = f'{1!r}'", 'without !r')

    def test_given_names_cannot_be_changed(self):
        with self.assertRaisesRegex(ScriptError, 'is given'):
            run_script('params = 1', {'params': Record('params', {})})
        self.refused('max = 3', 'is given')

    def test_a_list_that_holds_itself_does_not_break_anything(self):
        with self.assertRaisesRegex(ScriptError, 'nested too deeply|too long to show|steps'):
            run_script('a = [1]\na[0] = a\nb = str(a)', {})
        with self.assertRaisesRegex(ScriptError, 'steps'):
            run_script('a = [1]\na[0] = a\nb = a == a', {})

    def test_the_same_long_list_many_times_cannot_be_shown_or_compared(self):
        # Each list is short, but showing or comparing goes through 100 million items.
        start = 'a = [0] * 10000\nb = [a for i in range(10000)]\n'
        self.refused(start + 'c = str(b)', 'too long to show|steps')
        self.refused(start + "c = f'{b}'", 'too long to show|steps')
        self.refused(start + 'c = b == b', 'steps')
        self.refused(start + 'c = a in b', 'steps')
        self.refused(start + 'c = sorted(b)', 'steps')
        self.refused('a = [0] * 10000\nb = [a] * 10000\nc = str(b)', 'too long to show|steps')

    def test_unexpected_mistakes_become_messages(self):
        self.refused('x = [1] in {}', 'key of a dictionary')
        with self.assertRaisesRegex(ScriptError, 'key of a dictionary'):
            run_script('x = [1] in r', {'r': Record('r', {})})
        self.refused("x = sorted([1, 'a'])", 'numbers, or a list of texts')

    def test_deep_nesting_is_refused(self):
        self.refused('x = ' + '[' * 100 + ']' * 100, 'nested too deeply|cannot be read')
        self.refused('x = ' + '-' * 5000 + '1', 'nested too deeply|cannot be read')


class ScriptTests(unittest.TestCase):
    def test_a_script_returns_what_it_assigned(self):
        found = run_script('a = 1\nb = a + 1\nc, d = 3, 4', {})
        self.assertEqual(found, {'a': 1, 'b': 2, 'c': 3, 'd': 4})

    def test_loops_and_conditions(self):
        script = """
total = 0
for i in range(10):
    if i % 2:
        continue
    if i > 6:
        break
    total += i
else:
    total = -1
n = 0
while n < 5:
    n += 1
"""
        self.assertEqual(run_script(script, {}), {'total': 12, 'i': 8, 'n': 5})

    def test_items_of_own_lists_and_dictionaries_can_be_changed(self):
        found = run_script("d = {}\nd['x'] = 1\nd['x'] += 2\nl = [0, 0]\nl[1] = 5", {})
        self.assertEqual((found['d'], found['l']), ({'x': 3}, [0, 5]))

    def test_records_cannot_be_changed(self):
        with self.assertRaisesRegex(ScriptError, 'cannot be changed'):
            run_script("r['x'] = 1", {'r': Record('r', {'x': 0})})

    def test_mistakes_have_their_line(self):
        with self.assertRaises(ScriptError) as caught:
            run_script('a = 1\nb = a / 0', {})
        self.assertEqual((caught.exception.line, str(caught.exception)), (2, 'Line 2: Division by zero.'))

    def test_break_outside_a_loop(self):
        with self.assertRaisesRegex(ScriptError, 'only allowed in a loop'):
            run_script('break', {})

    def test_given_functions_can_be_called_with_names(self):
        calls = []
        record = Builtin('note', lambda text, level=1: calls.append((text, level)))
        run_script("note('hi', level=2)", {}, {'note': record})
        self.assertEqual(calls, [('hi', 2)])

    def test_check_script(self):
        self.assertIsNone(check_script('x = 1'))
        self.assertIn('Line 2', check_script('x = 1\nimport os'))


if __name__ == '__main__':
    unittest.main()
