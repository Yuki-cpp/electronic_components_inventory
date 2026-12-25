"""The values offered in dropdown lists."""

from flask import Blueprint, request

from ..categories import SEPARATOR, normalize_category, show_category, split_category
from ..choices import (
    LISTS,
    MAX_LENGTH,
    add_choice,
    find_choice,
    group_sizes,
    list_choices,
    nest_categories,
    remove_choice,
)
from .common import ApiError, body, count_parts, text_field

bp = Blueprint('choices', __name__, url_prefix='/api/choices')


@bp.get('/<name>')
def show_choices(name):
    require_list(name)
    lists = {key: list_choices(key) for key in LISTS}
    choices = lists[name]
    title, noun, _table, _column, required = LISTS[name]
    return {
        'name': name,
        'title': title,
        'noun': noun,
        'required': required,
        'lists': [{'name': key, 'title': LISTS[key][0], 'count': len(lists[key])} for key in LISTS],
        'tree': [describe_category(node) for node in nest_categories(choices)] if name == 'categories' else [],
        'groups': []
        if name == 'categories'
        else [
            {'title': group, 'choices': [{'value': choice['value'], 'parts': len(choice['parts'])} for choice in found]}
            for group, found in (group_sizes(choices) if name == 'sizes' else [('', choices)])
        ],
        'max_length': MAX_LENGTH,
    }


def describe_category(node):
    return {
        'value': node['value'],
        'label': node['label'],
        'parts': len(node['parts']),
        'children': [describe_category(child) for child in node['children']],
    }


def require_list(name):
    if name not in LISTS:
        raise ApiError('There is no such list.', status=404)


def read_value(name, text):
    return normalize_category(text) if name == 'categories' else ' '.join(text.split())


def show_value(name, value):
    return show_category(value) if name == 'categories' else value


@bp.post('/<name>')
def add(name):
    require_list(name)
    noun = LISTS[name][1]
    value = read_value(name, text_field(body(), 'value'))
    if not value:
        raise ApiError(f'Enter a {noun}.')
    if len(value) > MAX_LENGTH:
        raise ApiError(f'A {noun} can have at most {MAX_LENGTH} characters.')
    if find_choice(name, value):
        raise ApiError(f'“{show_value(name, value)}” is already in the list.')
    add_choice(name, value)
    return {'message': f'Added the {noun} “{show_value(name, value)}”.'}, 201


@bp.delete('/<name>')
def remove(name):
    """Remove a value. If that changes parts, the reply first tells how, and what to send to confirm it."""
    require_list(name)
    _title, noun, _table, _column, required = LISTS[name]
    choice = find_choice(name, read_value(name, request.args.get('value', '')))
    if choice is None:
        raise ApiError(f'This {noun} is not in the list any more.', status=404)
    count = len(choice['parts'])
    parts = count_parts(count)
    names = name_parts(choice['parts'])
    shown = show_value(name, choice['value'])
    above = show_category(SEPARATOR.join(split_category(choice['value'])[:-1])) if name == 'categories' else ''
    below = choice.get('below', 0)
    if count and required:
        raise ApiError(
            f'“{shown}” cannot be removed, because every such part needs a {noun} and {parts} '
            f'use{"s" if count == 1 else ""} it: {names}.'
        )

    # The number is checked, so that nothing is changed that the user was not told about.
    if (count or below) and request.args.get('confirmed') != f'{count}+{below}':
        effects = []
        if below:
            effects.append(f'{below} subcategor{"y" if below == 1 else "ies"} below it will be removed too.')
        if count and above:
            effects.append(f'{parts} will move up to “{above}”: {names}.')
        elif count and name == 'custom_field_names':
            effects.append(f'This field and its value will be deleted from {parts}: {names}.')
        elif count:
            effects.append(f'This {noun} will be cleared from {parts}: {names}.')
        if count:
            effects.append('The parts themselves stay in your inventory.')
        effects.append('This cannot be undone.')
        confirm = {'title': f'Remove “{shown}”?', 'effects': ' '.join(effects), 'confirmed': f'{count}+{below}'}
        raise ApiError('Confirm this first.', status=409, confirm=confirm)

    remove_choice(name, choice)
    result = ''
    if count:
        result = f' and moved {parts} to “{above}”' if above else f' and cleared it from {parts}'
    return {'message': f'Removed “{shown}”{result}.'}


def name_parts(parts, shown=5):
    more = len(parts) - shown
    return ', '.join(parts[:shown]) + (f' and {more} more' if more > 0 else '')
