"""A small and safe language for the formulas and scripts of parts and projects.

It looks like Python, but only a part of it can be used, and it does not run as Python: this module reads the program
and does each step itself. A script can only reach what it is given, never files, the network or the rest of the app,
and it stops after a number of steps. Values are numbers, texts, True, False, None, lists, dictionaries and records,
such as inputs.VIN, which can be read but not changed.
"""

import ast
import math
import re
from functools import lru_cache

MAX_SOURCE = 20_000
MAX_STEPS = 50_000
# The most items in a list, a dictionary or a range, and characters in a text.
MAX_ITEMS = 10_000
# How deep expressions may be inside each other.
MAX_DEPTH = 60
MAX_NUMBER = 1e30
# The most items that one run may make in all, so that a loop cannot fill the memory with lists.
MAX_MADE = 200_000
NAME = re.compile(r'[A-Za-z_][A-Za-z0-9_]*')
# A format such as .3g or >8.2f. Wide fields would make long texts.
FORMAT = re.compile(r'[<>^]?[+ -]?\d{0,2}(?:\.\d{1,2})?[eEfFgG%]?')

STATEMENTS = (
    ast.Module,
    ast.Expr,
    ast.Assign,
    ast.AugAssign,
    ast.If,
    ast.For,
    ast.While,
    ast.Break,
    ast.Continue,
    ast.Pass,
)
EXPRESSIONS = (
    ast.Expression,
    ast.BinOp,
    ast.UnaryOp,
    ast.BoolOp,
    ast.Compare,
    ast.IfExp,
    ast.Call,
    ast.keyword,
    ast.Name,
    ast.Constant,
    ast.List,
    ast.Tuple,
    ast.Dict,
    ast.Subscript,
    ast.Slice,
    ast.Attribute,
    ast.JoinedStr,
    ast.FormattedValue,
    ast.ListComp,
    ast.GeneratorExp,
    ast.comprehension,
    ast.Load,
    ast.Store,
)
OPERATORS = (
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.FloorDiv,
    ast.Mod,
    ast.Pow,
    ast.USub,
    ast.UAdd,
    ast.Not,
    ast.And,
    ast.Or,
    ast.Eq,
    ast.NotEq,
    ast.Lt,
    ast.LtE,
    ast.Gt,
    ast.GtE,
    ast.In,
    ast.NotIn,
    ast.Is,
    ast.IsNot,
)
ALLOWED = (*STATEMENTS, *EXPRESSIONS, *OPERATORS)
# What people may try, with what to do instead.
NOT_ALLOWED = {
    ast.Import: 'Scripts cannot import anything. The math functions are there already, such as sqrt and log.',
    ast.ImportFrom: 'Scripts cannot import anything. The math functions are there already, such as sqrt and log.',
    ast.FunctionDef: 'Scripts cannot define functions.',
    ast.Lambda: 'Scripts cannot define functions.',
    ast.ClassDef: 'Scripts cannot define classes.',
    ast.Return: 'Scripts have no return. Assign the result to a name, or use draw, provide or companion.',
    ast.Delete: 'Scripts cannot delete names.',
    ast.Try: 'Scripts cannot catch errors. Check the values with if instead.',
    ast.With: 'Scripts cannot use with.',
    ast.Global: 'Scripts cannot use global.',
    ast.Nonlocal: 'Scripts cannot use nonlocal.',
    ast.Starred: 'Scripts cannot use * in calls or lists.',
    ast.NamedExpr: 'Use a separate line to assign a name.',
}


class ScriptError(Exception):
    """A script or formula that cannot run, with a message meant for the user and its line."""

    def __init__(self, message, line=None):
        super().__init__(message)
        self.message = message
        self.line = line

    def __str__(self):
        return f'Line {self.line}: {self.message}' if self.line else self.message


class _Stop(Exception):
    def __init__(self, kind):
        self.kind = kind


class Record:
    """A value with named parts that a script can read, but not change. Its parts are also there with record['name']."""

    __slots__ = ('_label', '_items')

    def __init__(self, label, items):
        self._label = label
        self._items = dict(items)

    def get(self, name):
        if name not in self._items:
            known = ', '.join(self._items) or 'nothing'
            raise ScriptError(f'{self._label} has no {name}. It has {known}.')
        return self._items[name]

    def __contains__(self, name):
        return name in self._items

    def keys(self):
        return list(self._items)

    def __eq__(self, other):
        return isinstance(other, Record) and self._items == other._items

    def __hash__(self):
        return id(self)

    def __repr__(self):
        return f'Record({self._label!r}, {self._items!r})'


class Builtin:
    """A function that scripts may call."""

    __slots__ = ('function', 'name')

    def __init__(self, name, function):
        self.name = name
        self.function = function

    def __repr__(self):
        return f'<function {self.name}>'


def check_number(value):
    """Refuse numbers that would be too large to be of any use, or no number at all."""
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        if abs(value) > MAX_NUMBER:
            raise ScriptError('A number became too large.')
        return value
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value) or abs(value) > MAX_NUMBER):
        raise ScriptError('A number became too large, or was divided by zero.')
    return value


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def check_size(value):
    if isinstance(value, (str, list, tuple, dict)) and len(value) > MAX_ITEMS:
        raise ScriptError(f'A text or list can have at most {MAX_ITEMS:,} items.')
    return value


def type_name(value):
    if isinstance(value, bool):
        return 'True or False'
    if is_number(value):
        return 'a number'
    if value is None:
        return 'None'
    return {
        str: 'a text',
        list: 'a list',
        tuple: 'a list',
        dict: 'a dictionary',
        Record: 'a record',
        Builtin: 'a function',
    }.get(type(value), 'a value')


def validate(tree):
    """Refuse what scripts cannot do, before anything runs."""

    def visit(node, depth):
        if depth > MAX_DEPTH:
            raise ScriptError('The formula is nested too deeply.', getattr(node, 'lineno', None))
        line = getattr(node, 'lineno', None)
        if type(node) in NOT_ALLOWED:
            raise ScriptError(NOT_ALLOWED[type(node)], line)
        if not isinstance(node, ALLOWED):
            raise ScriptError(f'Scripts cannot use {type(node).__name__}.', line)
        if isinstance(node, ast.Name) and node.id.startswith('__'):
            raise ScriptError(f'Names cannot start with two underscores: {node.id}.', line)
        if isinstance(node, ast.Attribute) and node.attr.startswith('_'):
            raise ScriptError(f'Names after a dot cannot start with an underscore: {node.attr}.', line)
        if isinstance(node, ast.Constant) and not isinstance(node.value, (int, float, str, bool, type(None))):
            raise ScriptError('Only numbers, texts, True, False and None can be written out.', line)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            check_number(node.value)
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and len(node.value) > MAX_ITEMS:
            raise ScriptError('A text is too long.', line)
        if isinstance(node, ast.Call) and not isinstance(node.func, (ast.Name, ast.Attribute)):
            raise ScriptError('Only functions can be called, such as max(a, b).', line)
        if isinstance(node, ast.FormattedValue) and node.format_spec is not None:
            spec = node.format_spec
            if not (
                isinstance(spec, ast.JoinedStr)
                and all(isinstance(part, ast.Constant) for part in spec.values)
                and FORMAT.fullmatch(''.join(part.value for part in spec.values))
            ):
                raise ScriptError('Use a simple format, such as {value:.3g}.', line)
        if isinstance(node, ast.FormattedValue) and node.conversion != -1:
            raise ScriptError('Use {value} without !r, !s or !a.', line)
        if isinstance(node, ast.comprehension) and node.is_async:
            raise ScriptError('Scripts cannot use async.', line)
        if isinstance(node, (ast.Assign, ast.AugAssign, ast.For, ast.comprehension)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                check_target(target, line, isinstance(node, (ast.Assign, ast.AugAssign)))
        for child in ast.iter_child_nodes(node):
            visit(child, depth + 1)

    visit(tree, 0)


def check_target(target, line, may_be_item):
    if isinstance(target, ast.Name):
        return
    if isinstance(target, (ast.Tuple, ast.List)):
        for item in target.elts:
            check_target(item, line, False)
        return
    if isinstance(target, ast.Subscript) and may_be_item:
        return
    raise ScriptError('Only names, and items of lists and dictionaries, can be assigned.', line)


@lru_cache(maxsize=512)
def parse_script(source):
    """Return a checked script. Raise ScriptError for one that is not allowed or has a mistake."""
    if len(source) > MAX_SOURCE:
        raise ScriptError(f'A script can have at most {MAX_SOURCE:,} characters.')
    tree = parse(source, 'exec')
    validate(tree)
    return tree


@lru_cache(maxsize=2048)
def parse_formula(source):
    """Return a checked formula: one expression, such as (vin - vf) / i."""
    source = source.strip()
    if not source:
        raise ScriptError('The formula is empty.')
    if len(source) > MAX_SOURCE:
        raise ScriptError('The formula is too long.')
    tree = parse(source, 'eval')
    validate(tree)
    return tree


def parse(source, mode):
    try:
        return ast.parse(source, mode=mode)
    except SyntaxError as error:
        message = (error.msg or 'invalid syntax').replace('invalid syntax', 'This is not a formula or script')
        raise ScriptError(f'{message[0].upper()}{message[1:]}.'.replace('..', '.'), error.lineno) from None
    except (ValueError, RecursionError, MemoryError):
        raise ScriptError('The script cannot be read.') from None


class Interpreter:
    """Runs one checked script or formula in a set of names, counting the steps."""

    def __init__(self, names, builtins=None, max_steps=MAX_STEPS):
        # What the script was given, which it cannot change.
        self.given = dict(names)
        self.builtins = {**BUILTINS, **(builtins or {})}
        self.variables = {}
        self.steps = 0
        self.max_steps = max_steps
        self.made = 0
        self.line = None

    def charge(self, *values):
        """Count the steps that work on long lists and texts takes, beyond the step of the node itself.

        Lists inside lists count with all their items, also when the same list is in there many times, because
        comparing or showing them goes through every item."""
        for value in values:
            if isinstance(value, (str, list, tuple, dict)):
                self.steps += deep_size(value, (self.max_steps - self.steps + 1) * 10) // 10
        if self.steps > self.max_steps:
            raise ScriptError(f'The script took more than {self.max_steps:,} steps. Is there a loop that never ends?')

    def make(self, value):
        """Count what a list, a dictionary or a text adds, and refuse one that is too large."""
        if isinstance(value, (str, list, tuple, dict)):
            check_size(value)
            self.charge(value)
            self.made += len(value)
            if self.made > MAX_MADE:
                raise ScriptError(f'The script made more than {MAX_MADE:,} items of lists and texts.')
        return value

    def step(self, node):
        self.steps += 1
        if self.steps > self.max_steps:
            raise ScriptError(f'The script took more than {self.max_steps:,} steps. Is there a loop that never ends?')
        self.line = getattr(node, 'lineno', self.line)

    def run(self, tree):
        """Run a script, and return the names it assigned."""
        try:
            self.block(tree.body)
        except _Stop as stop:
            raise ScriptError(f'{stop.kind} is only allowed in a loop.', self.line) from None
        except ScriptError as error:
            error.line = error.line or self.line
            raise
        except RecursionError:
            raise ScriptError('The script is nested too deeply.', self.line) from None
        except (TypeError, ValueError, ArithmeticError, LookupError, MemoryError):
            # A mistake that the checks above did not catch. It must never stop the page that shows the result.
            raise ScriptError('This cannot be worked out. Check the types of the values.', self.line) from None
        return self.variables

    def evaluate(self, tree):
        """Return the value of a formula."""
        try:
            return self.value(tree.body)
        except ScriptError as error:
            error.line = None
            raise
        except RecursionError:
            raise ScriptError('The formula is nested too deeply.') from None
        except (TypeError, ValueError, ArithmeticError, LookupError, MemoryError):
            raise ScriptError('This cannot be worked out. Check the types of the values.') from None

    def block(self, statements):
        for statement in statements:
            self.statement(statement)

    def statement(self, node):
        self.step(node)
        if isinstance(node, ast.Expr):
            self.value(node.value)
        elif isinstance(node, ast.Assign):
            value = self.value(node.value)
            for target in node.targets:
                self.assign(target, value)
        elif isinstance(node, ast.AugAssign):
            current = self.value(load_of(node.target))
            self.assign(node.target, self.make(self.operate(node.op, current, self.value(node.value))))
        elif isinstance(node, ast.If):
            self.block(node.body if self.truth(self.value(node.test)) else node.orelse)
        elif isinstance(node, ast.For):
            self.loop_for(node)
        elif isinstance(node, ast.While):
            self.loop_while(node)
        elif isinstance(node, ast.Break):
            raise _Stop('break')
        elif isinstance(node, ast.Continue):
            raise _Stop('continue')
        elif not isinstance(node, ast.Pass):
            raise ScriptError(f'Scripts cannot use {type(node).__name__}.')

    def loop_for(self, node):
        broken = False
        for item in self.iterate(self.value(node.iter)):
            self.assign(node.target, item)
            try:
                self.block(node.body)
            except _Stop as stop:
                if stop.kind == 'break':
                    broken = True
                    break
        if not broken:
            self.block(node.orelse)

    def loop_while(self, node):
        broken = False
        while self.truth(self.value(node.test)):
            self.step(node)
            try:
                self.block(node.body)
            except _Stop as stop:
                if stop.kind == 'break':
                    broken = True
                    break
        if not broken:
            self.block(node.orelse)

    def iterate(self, value):
        if isinstance(value, (list, tuple, str, dict)):
            return self.make(list(value))
        if isinstance(value, Record):
            return value.keys()
        raise ScriptError(f'A loop needs a list, a text or a dictionary, not {type_name(value)}.')

    def assign(self, target, value):
        if isinstance(target, ast.Name):
            if target.id in self.given or target.id in self.builtins:
                raise ScriptError(f'{target.id} is given, so it cannot be changed. Choose another name.')
            self.variables[target.id] = value
        elif isinstance(target, (ast.Tuple, ast.List)):
            items = self.iterate(value) if not isinstance(value, dict) else list(value)
            if len(items) != len(target.elts):
                raise ScriptError(f'{len(target.elts)} names, but {len(items)} values.')
            for name, item in zip(target.elts, items, strict=True):
                self.assign(name, item)
        elif isinstance(target, ast.Subscript):
            container = self.value(target.value)
            key = self.value(target.slice)
            if isinstance(container, dict):
                check_key(key)
                container[key] = value
                check_size(container)
            elif isinstance(container, list):
                if not isinstance(key, int) or isinstance(key, bool):
                    raise ScriptError('The place in a list must be a whole number.')
                try:
                    container[key] = value
                except IndexError:
                    raise ScriptError(f'The list has no place {key}.') from None
            else:
                raise ScriptError(f'{type_name(container).capitalize()} cannot be changed.')
        else:
            raise ScriptError('That cannot be assigned.')

    def find(self, name):
        for names in (self.variables, self.given, self.builtins):
            if name in names:
                return names[name]
        raise ScriptError(f'There is no {name}.')

    def truth(self, value):
        if isinstance(value, Record):
            return True
        return bool(value)

    def value(self, node):
        self.step(node)
        method = getattr(self, f'value_{type(node).__name__}', None)
        if method is None:
            raise ScriptError(f'Scripts cannot use {type(node).__name__}.')
        return method(node)

    def value_Constant(self, node):
        return node.value

    def value_Name(self, node):
        return self.find(node.id)

    def value_List(self, node):
        return self.make([self.value(item) for item in node.elts])

    def value_Tuple(self, node):
        return self.make([self.value(item) for item in node.elts])

    def value_Dict(self, node):
        found = {}
        for key, item in zip(node.keys, node.values, strict=True):
            if key is None:
                raise ScriptError('Scripts cannot use ** in dictionaries.')
            key = self.value(key)
            check_key(key)
            found[key] = self.value(item)
        return self.make(found)

    def value_Attribute(self, node):
        record = self.value(node.value)
        if not isinstance(record, Record):
            raise ScriptError(f'{type_name(record).capitalize()} has no .{node.attr}.')
        return record.get(node.attr)

    def value_Subscript(self, node):
        container = self.value(node.value)
        if isinstance(node.slice, ast.Slice):
            if not isinstance(container, (list, tuple, str)):
                raise ScriptError(f'Only lists and texts can be cut, not {type_name(container)}.')
            parts = [None if part is None else self.value(part) for part in (node.slice.lower, node.slice.upper)]
            step = None if node.slice.step is None else self.value(node.slice.step)
            for part in (*parts, step):
                if part is not None and (not isinstance(part, int) or isinstance(part, bool)):
                    raise ScriptError('The places of a cut must be whole numbers.')
            if step == 0:
                raise ScriptError('The step of a cut cannot be 0.')
            found = container[parts[0] : parts[1] : step]
            return self.make(list(found) if isinstance(found, tuple) else found)
        key = self.value(node.slice)
        if isinstance(container, Record):
            if not isinstance(key, str):
                raise ScriptError('The name of a part of a record must be a text.')
            return container.get(key)
        if isinstance(container, dict):
            check_key(key)
            if key not in container:
                raise ScriptError(f'The dictionary has no {key!r}.')
            return container[key]
        if isinstance(container, (list, tuple, str)):
            if not isinstance(key, int) or isinstance(key, bool):
                raise ScriptError('The place in a list must be a whole number.')
            try:
                return container[key]
            except IndexError:
                raise ScriptError(f'There is no place {key}: it has {len(container)} items.') from None
        raise ScriptError(f'{type_name(container).capitalize()} has no items.')

    def value_UnaryOp(self, node):
        operand = self.value(node.operand)
        if isinstance(node.op, ast.Not):
            return not self.truth(operand)
        if not is_number(operand) and not isinstance(operand, bool):
            raise ScriptError(f'Only numbers can have a sign, not {type_name(operand)}.')
        return check_number(-operand if isinstance(node.op, ast.USub) else +operand)

    def value_BinOp(self, node):
        return self.make(self.operate(node.op, self.value(node.left), self.value(node.right)))

    def operate(self, op, left, right):
        numbers = (is_number(left) or isinstance(left, bool)) and (is_number(right) or isinstance(right, bool))
        if isinstance(op, ast.Add):
            if numbers:
                return check_number(left + right)
            if isinstance(left, str) and isinstance(right, str):
                return check_size(left + right)
            if isinstance(left, (list, tuple)) and isinstance(right, (list, tuple)):
                return check_size([*left, *right])
            raise ScriptError(f'{type_name(left).capitalize()} and {type_name(right)} cannot be added.')
        if isinstance(op, ast.Mult):
            if numbers:
                return check_number(left * right)
            for sequence, times in ((left, right), (right, left)):
                if isinstance(sequence, (str, list, tuple)) and isinstance(times, int) and not isinstance(times, bool):
                    if len(sequence) * max(times, 0) > MAX_ITEMS:
                        raise ScriptError(f'A text or list can have at most {MAX_ITEMS:,} items.')
                    result = sequence * times
                    return list(result) if isinstance(result, tuple) else result
            raise ScriptError(f'{type_name(left).capitalize()} and {type_name(right)} cannot be multiplied.')
        if not numbers:
            raise ScriptError(f'This needs two numbers, not {type_name(left)} and {type_name(right)}.')
        try:
            if isinstance(op, ast.Sub):
                return check_number(left - right)
            if isinstance(op, ast.Div):
                return check_number(left / right)
            if isinstance(op, ast.FloorDiv):
                return check_number(left // right)
            if isinstance(op, ast.Mod):
                return check_number(left % right)
            if isinstance(op, ast.Pow):
                if abs(right) > 1000 or (isinstance(right, int) and abs(left) > 1e6 and right > 10):
                    raise ScriptError('A power became too large.')
                result = left**right
                if isinstance(result, complex):
                    raise ScriptError('A negative number has no such root.')
                return check_number(result)
        except ZeroDivisionError:
            raise ScriptError('Division by zero.') from None
        except OverflowError:
            raise ScriptError('A number became too large.') from None
        raise ScriptError('Scripts cannot use this operator.')

    def value_BoolOp(self, node):
        is_and = isinstance(node.op, ast.And)
        value = None
        for item in node.values:
            value = self.value(item)
            if self.truth(value) != is_and:
                return value
        return value

    def value_Compare(self, node):
        left = self.value(node.left)
        for op, item in zip(node.ops, node.comparators, strict=True):
            right = self.value(item)
            self.charge(left, right)
            if not self.compare(op, left, right):
                return False
            left = right
        return True

    def compare(self, op, left, right):
        if isinstance(op, (ast.Is, ast.IsNot)):
            if right is not None and left is not None:
                raise ScriptError('Use is only with None, as in "if value is None".')
            return (left is right) == isinstance(op, ast.Is)
        if isinstance(op, (ast.In, ast.NotIn)):
            if isinstance(right, str) and not isinstance(left, str):
                raise ScriptError('Only a text can be in a text.')
            if not isinstance(right, (list, tuple, dict, str, Record)):
                raise ScriptError(f'in needs a list, a text or a dictionary, not {type_name(right)}.')
            if isinstance(right, (dict, Record)):
                check_key(left)
            return (left in right) == isinstance(op, ast.In)
        if isinstance(op, (ast.Eq, ast.NotEq)):
            return (left == right) == isinstance(op, ast.Eq)
        both_numbers = (is_number(left) or isinstance(left, bool)) and (is_number(right) or isinstance(right, bool))
        if not both_numbers and not (isinstance(left, str) and isinstance(right, str)):
            raise ScriptError(f'{type_name(left).capitalize()} and {type_name(right)} cannot be compared.')
        if isinstance(op, ast.Lt):
            return left < right
        if isinstance(op, ast.LtE):
            return left <= right
        if isinstance(op, ast.Gt):
            return left > right
        return left >= right

    def value_IfExp(self, node):
        return self.value(node.body) if self.truth(self.value(node.test)) else self.value(node.orelse)

    def value_Call(self, node):
        function = self.value(node.func)
        if not isinstance(function, Builtin):
            raise ScriptError(f'{type_name(function).capitalize()} cannot be called.')
        arguments = [self.value(item) for item in node.args]
        keywords = {}
        for keyword in node.keywords:
            if keyword.arg is None:
                raise ScriptError('Scripts cannot use ** in calls.')
            keywords[keyword.arg] = self.value(keyword.value)
        self.charge(*arguments, *keywords.values())
        try:
            result = function.function(*arguments, **keywords)
        except ScriptError:
            raise
        except TypeError as error:
            raise ScriptError(f'{function.name} was called wrongly: {plain_type_error(error)}') from None
        except (ValueError, ArithmeticError) as error:
            raise ScriptError(f'{function.name}: {error}') from None
        if isinstance(result, (int, float)):
            check_number(result)
        return self.make(result)

    def value_JoinedStr(self, node):
        parts = []
        for part in node.values:
            if isinstance(part, ast.Constant):
                parts.append(part.value)
                continue
            value = self.value(part.value)
            spec = ''.join(item.value for item in part.format_spec.values) if part.format_spec else ''
            if spec and not is_number(value):
                raise ScriptError(f'Only numbers can have a format, not {type_name(value)}.')
            parts.append(format(value, spec) if spec else show_plain(value))
        return self.make(''.join(parts))

    def value_ListComp(self, node):
        return self.comprehend(node)

    def value_GeneratorExp(self, node):
        return self.comprehend(node)

    def comprehend(self, node):
        found = []
        saved = dict(self.variables)

        def walk(index):
            if index == len(node.generators):
                found.append(self.value(node.elt))
                check_size(found)
                self.make([None])
                return
            generator = node.generators[index]
            for item in self.iterate(self.value(generator.iter)):
                self.step(generator)
                self.assign(generator.target, item)
                if all(self.truth(self.value(test)) for test in generator.ifs):
                    walk(index + 1)

        try:
            walk(0)
        finally:
            # The names of the loop stay inside it.
            self.variables.clear()
            self.variables.update(saved)
        return found


def load_of(target):
    """Return the expression that reads what an augmented assignment changes."""
    if isinstance(target, ast.Name):
        return ast.copy_location(ast.Name(target.id, ast.Load()), target)
    if isinstance(target, ast.Subscript):
        return ast.copy_location(ast.Subscript(target.value, target.slice, ast.Load()), target)
    raise ScriptError('That cannot be changed with this operator.')


def check_key(key):
    if not isinstance(key, (str, int, float, bool)) and key is not None:
        raise ScriptError(f'A key of a dictionary must be a text or a number, not {type_name(key)}.')


def plain_type_error(error):
    return re.sub(r'<lambda>\(\)|\w+\(\) ', '', str(error)).strip() + '.'


def deep_size(value, limit):
    """Return how many items a value has, with those of the lists and dictionaries in it, or more than limit."""
    count = 0
    waiting = [value]
    while waiting and count <= limit:
        item = waiting.pop()
        if isinstance(item, str):
            count += len(item)
        elif isinstance(item, (list, tuple)):
            count += len(item)
            waiting.extend(item)
        elif isinstance(item, dict):
            count += len(item)
            waiting.extend(item.keys())
            waiting.extend(item.values())
    return count


def show_plain(value, limit=MAX_ITEMS):
    """Return a value as a text. Raise ScriptError for one that would be longer than limit, such as a list that holds
    itself."""
    if deep_size(value, limit) > limit:
        raise ScriptError(f'That is too long to show: a text can have at most {limit:,} characters.')
    return show_short(value)


def show_short(value):
    if isinstance(value, float):
        return f'{value:.6g}'
    if value is None:
        return 'None'
    if isinstance(value, (list, tuple)):
        return '[' + ', '.join(show_short(item) for item in value) + ']'
    if isinstance(value, dict):
        return '{' + ', '.join(f'{show_short(key)}: {show_short(item)}' for key, item in value.items()) + '}'
    if isinstance(value, Record):
        return value._label
    return str(value)


# What every script can use.


def numbers_of(values, name):
    if len(values) == 1 and isinstance(values[0], (list, tuple)):
        values = values[0]
    if not values:
        raise ScriptError(f'{name} needs at least one number.')
    for value in values:
        if not (is_number(value) or isinstance(value, bool)):
            raise ScriptError(f'{name} needs numbers, not {type_name(value)}.')
    return values


def need_number(value, name):
    if not (is_number(value) or isinstance(value, bool)):
        raise ScriptError(f'{name} needs a number, not {type_name(value)}.')
    return value


def script_range(*arguments):
    for value in arguments:
        if not isinstance(value, int) or isinstance(value, bool):
            raise ScriptError('range needs whole numbers.')
    values = range(*arguments)
    if len(values) > MAX_ITEMS:
        raise ScriptError(f'A range can have at most {MAX_ITEMS:,} numbers.')
    return list(values)


def script_round(value, digits=0):
    need_number(value, 'round')
    if not isinstance(digits, int) or not -15 <= digits <= 15:
        raise ScriptError('round needs a whole number of digits from -15 to 15.')
    result = round(value, digits)
    return int(result) if digits <= 0 else result


def script_int(value):
    if isinstance(value, str):
        if len(value) > 30:
            raise ScriptError('That text is too long for a number.')
        return int(value.strip())
    return int(need_number(value, 'int'))


def script_float(value):
    if isinstance(value, str):
        if len(value) > 50:
            raise ScriptError('That text is too long for a number.')
        return check_number(float(value.strip()))
    return float(need_number(value, 'float'))


def script_str(value):
    return show_plain(value)


def script_len(value):
    if isinstance(value, Record):
        return len(value.keys())
    if not isinstance(value, (str, list, tuple, dict)):
        raise ScriptError(f'len needs a text or a list, not {type_name(value)}.')
    return len(value)


def script_sum(values):
    if not isinstance(values, (list, tuple)):
        raise ScriptError('sum needs a list of numbers.')
    return sum(numbers_of(values, 'sum')) if values else 0


def script_sorted(values, reverse=False):
    if not isinstance(values, (list, tuple)):
        raise ScriptError('sorted needs a list.')
    try:
        return sorted(values, reverse=bool(reverse))
    except TypeError:
        raise ScriptError('sorted needs a list of numbers, or a list of texts.') from None


def script_log(value, base=None):
    need_number(value, 'log')
    if value <= 0:
        raise ScriptError('log needs a number above zero.')
    return math.log(value) if base is None else math.log(value, need_number(base, 'log'))


def positive_root(value):
    need_number(value, 'sqrt')
    if value < 0:
        raise ScriptError('sqrt needs a number that is not negative.')
    return math.sqrt(value)


def clamp(value, lowest, highest):
    for item in (value, lowest, highest):
        need_number(item, 'clamp')
    if lowest > highest:
        raise ScriptError('clamp needs the lowest value first.')
    return min(max(value, lowest), highest)


# The E series of preferred values, from IEC 60063.
SERIES = {
    'E3': (10, 22, 47),
    'E6': (10, 15, 22, 33, 47, 68),
    'E12': (10, 12, 15, 18, 22, 27, 33, 39, 47, 56, 68, 82),
    'E24': (10, 11, 12, 13, 15, 16, 18, 20, 22, 24, 27, 30, 33, 36, 39, 43, 47, 51, 56, 62, 68, 75, 82, 91),
    'E48': (
        100, 105, 110, 115, 121, 127, 133, 140, 147, 154, 162, 169, 178, 187, 196, 205, 215, 226, 237, 249, 261, 274,
        287, 301, 316, 332, 348, 365, 383, 402, 422, 442, 464, 487, 511, 536, 562, 590, 619, 649, 681, 715, 750, 787,
        825, 866, 909, 953,
    ),
    'E96': (
        100, 102, 105, 107, 110, 113, 115, 118, 121, 124, 127, 130, 133, 137, 140, 143, 147, 150, 154, 158, 162, 165,
        169, 174, 178, 182, 187, 191, 196, 200, 205, 210, 215, 221, 226, 232, 237, 243, 249, 255, 261, 267, 274, 280,
        287, 294, 301, 309, 316, 324, 332, 340, 348, 357, 365, 374, 383, 392, 402, 412, 422, 432, 442, 453, 464, 475,
        487, 499, 511, 523, 536, 549, 562, 576, 590, 604, 619, 634, 649, 665, 681, 698, 715, 732, 750, 768, 787, 806,
        825, 845, 866, 887, 909, 931, 953, 976,
    ),
}  # fmt: skip


def nearest(value, series='E24', direction='nearest'):
    """Return the preferred value of an E series that is nearest, or the next one up or down."""
    need_number(value, 'nearest')
    if value <= 0:
        raise ScriptError('nearest needs a value above zero.')
    if series not in SERIES:
        raise ScriptError(f'nearest knows the series {", ".join(SERIES)}.')
    if direction not in ('nearest', 'up', 'down'):
        raise ScriptError('nearest goes "nearest", "up" or "down".')
    digits = SERIES[series]
    scale = len(str(digits[0])) - 1
    power = math.floor(math.log10(value)) - scale
    candidates = [digit * 10.0**exponent for exponent in (power - 1, power, power + 1) for digit in digits]
    candidates = [float(f'{candidate:.6g}') for candidate in candidates]
    if direction == 'up':
        return min(candidate for candidate in candidates if candidate >= value * (1 - 1e-9))
    if direction == 'down':
        return max(candidate for candidate in candidates if candidate <= value * (1 + 1e-9))
    return min(candidates, key=lambda candidate: abs(math.log(candidate / value)))


def parallel(*values):
    """Return what resistors in parallel make, or capacitors in series."""
    values = numbers_of(values, 'parallel')
    if any(value <= 0 for value in values):
        raise ScriptError('parallel needs values above zero.')
    return 1 / sum(1 / value for value in values)


def pure(name, function):
    return Builtin(name, function)


BUILTINS = {
    'abs': pure('abs', lambda value: abs(need_number(value, 'abs'))),
    'min': pure('min', lambda *values: min(numbers_of(values, 'min'))),
    'max': pure('max', lambda *values: max(numbers_of(values, 'max'))),
    'round': pure('round', script_round),
    'sum': pure('sum', script_sum),
    'len': pure('len', script_len),
    'range': pure('range', script_range),
    'int': pure('int', script_int),
    'float': pure('float', script_float),
    'str': pure('str', script_str),
    'bool': pure('bool', lambda value: bool(value)),
    'sorted': pure('sorted', script_sorted),
    'any': pure('any', lambda values: any(values) if isinstance(values, (list, tuple)) else bool(values)),
    'all': pure('all', lambda values: all(values) if isinstance(values, (list, tuple)) else bool(values)),
    'sqrt': pure('sqrt', positive_root),
    'log': pure('log', script_log),
    'log10': pure('log10', lambda value: script_log(value, 10)),
    'exp': pure('exp', lambda value: math.exp(min(need_number(value, 'exp'), 600))),
    'ceil': pure('ceil', lambda value: math.ceil(need_number(value, 'ceil'))),
    'floor': pure('floor', lambda value: math.floor(need_number(value, 'floor'))),
    'clamp': pure('clamp', clamp),
    'nearest': pure('nearest', nearest),
    'parallel': pure('parallel', parallel),
    'pi': math.pi,
    'e': math.e,
}


def run_script(source, names, builtins=None):
    """Run a script and return the names that it assigned. Raise ScriptError."""
    tree = parse_script(source)
    return Interpreter(names, builtins).run(tree)


def evaluate_formula(source, names, builtins=None):
    """Return the value of a formula. Raise ScriptError."""
    tree = parse_formula(source)
    return Interpreter(names, builtins).evaluate(tree)


def check_script(source):
    """Return the mistake in a script, or None, without running it."""
    try:
        parse_script(source)
    except ScriptError as error:
        return str(error)
    return None


def check_formula(source):
    try:
        parse_formula(source)
    except ScriptError as error:
        return str(error)
    return None


def is_name(text):
    return bool(NAME.fullmatch(text))
