"""What the parts of the API share: reading requests, and answering with errors."""

from functools import wraps

from flask import request

from ..network import may_manage


class ApiError(Exception):
    """A request that cannot be done, with a message meant for the user."""

    def __init__(self, *messages, status=400, **details):
        super().__init__(' '.join(messages))
        self.messages = messages
        self.status = status
        self.details = details

    def reply(self):
        return {'error': str(self), 'errors': list(self.messages), **self.details}, self.status


def as_text(value):
    """Return a value from JSON as the text a form would have sent."""
    if value is None or isinstance(value, (dict, list)):
        return ''
    return str(value)


def body():
    """Return the JSON object in the request. Its lists and objects stay as they are, anything else becomes text."""
    data = request.get_json(silent=True)
    return read_form(data)


def read_form(data):
    if not isinstance(data, dict):
        return {}
    return {name: value if isinstance(value, (dict, list)) else as_text(value) for name, value in data.items()}


def is_yes(value):
    return value == 'True'


def text_field(form, name):
    value = form.get(name, '')
    return value.strip() if isinstance(value, str) else ''


def text_list(form, name):
    """Return a list of texts from the request without repeating any."""
    values = form.get(name)
    return list(dict.fromkeys(as_text(value) for value in values)) if isinstance(values, list) else []


def count_parts(count):
    return f'{count} part{"" if count == 1 else "s"}'


def this_computer_only(view):
    """Refuse other devices, even when they are signed in. On a server there is no such computer, so all may do it."""

    @wraps(view)
    def guarded(*args, **kwargs):
        refuse_other_devices()
        return view(*args, **kwargs)

    return guarded


def refuse_other_devices():
    if not may_manage():
        raise ApiError('This is only available on the computer the app runs on.', status=403)
