"""Letting AI agents use the inventory, with the Model Context Protocol (MCP) over HTTP.

Each message is a request of its own with the agent's key, and the answer is one JSON object. That is all of the
"Streamable HTTP" transport that a server without sessions and without messages of its own needs. Agents of both kinds
can connect: those that say which version they speak with every message (from 2026-07-28 on), and older ones that agree
on it first. See https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/streamable-http
"""

import base64
import binascii
import json

from flask import Blueprint, current_app, request

from . import __version__
from .agent_tools import INSTRUCTIONS, NO_STOCK, ToolError, UnknownToolError, call_tool, describe_tools
from .agents import find_agent

PATH = '/mcp'
MAX_MESSAGE = 1024 * 1024
MODERN_VERSIONS = ('2026-07-28',)
# The newest one first, which is offered to agents that ask for one we do not know.
OLDER_VERSIONS = ('2025-11-25', '2025-06-18', '2025-03-26')
META = 'io.modelcontextprotocol/'
SERVER = {'name': 'component-inventory', 'title': 'Component Inventory', 'version': __version__}
# How long an agent may go on using the list of tools. A new permission should show soon.
TOOLS_LIFETIME = 60_000

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601
INVALID_PARAMS = -32602
HEADER_MISMATCH = -32020
UNSUPPORTED_VERSION = -32022

bp = Blueprint('mcp', __name__)


class ProtocolError(Exception):
    """A message that does not follow the protocol."""

    def __init__(self, code, message, status=400, **data):
        super().__init__(message)
        self.code = code
        self.status = status
        self.data = data


@bp.route(PATH, methods=['GET', 'DELETE'])
def refuse_streams():
    """Older agents ask here for messages of the server, or end their session. There are neither."""
    return '', 405, {'Allow': 'POST'}


@bp.post(PATH)
def answer():
    request.max_content_length = MAX_MESSAGE
    scheme, _, key = request.headers.get('Authorization', '').partition(' ')
    agent = find_agent(key.strip()) if scheme.casefold() == 'bearer' else None
    if agent is None:
        text = 'This key does not work. Make a new one in the settings of Component Inventory, under Agents.'
        return {'error': text}, 401, {'WWW-Authenticate': 'Bearer realm="Component Inventory"'}
    message_id = None
    try:
        message = read_message()
        if 'id' not in message:
            # A notification. Nothing here depends on one.
            return '', 202
        message_id = message['id']
        return {'jsonrpc': '2.0', 'id': message_id, 'result': reply_to(message, agent)}
    except ProtocolError as error:
        details = {'code': error.code, 'message': str(error), **({'data': error.data} if error.data else {})}
        return {'jsonrpc': '2.0', 'id': message_id, 'error': details}, error.status


def read_message():
    try:
        message = json.loads(request.get_data())
    except (ValueError, RecursionError):
        raise ProtocolError(PARSE_ERROR, 'The message is not JSON.') from None
    if not isinstance(message, dict) or message.get('jsonrpc') != '2.0' or not isinstance(message.get('method'), str):
        raise ProtocolError(INVALID_REQUEST, 'Send one JSON-RPC 2.0 request.')
    if 'id' in message and (isinstance(message['id'], bool) or not isinstance(message['id'], (str, int))):
        raise ProtocolError(INVALID_REQUEST, 'The ID of a request must be a text or a whole number.')
    if not isinstance(message.setdefault('params', {}), dict):
        raise ProtocolError(INVALID_PARAMS, 'The parameters must be an object.')
    return message


def reply_to(message, agent):
    method, params = message['method'], message['params']
    if not is_modern(method, params):
        return reply_to_older(method, params, agent)
    check_modern(method, params)
    if method == 'server/discover':
        result = {
            'supportedVersions': [*MODERN_VERSIONS, *OLDER_VERSIONS],
            'capabilities': {'tools': {}},
            'instructions': write_instructions(agent),
            'ttlMs': TOOLS_LIFETIME,
            'cacheScope': 'private',
        }
    elif method == 'tools/list':
        result = {**list_tools(agent), 'ttlMs': TOOLS_LIFETIME, 'cacheScope': 'private'}
    elif method == 'tools/call':
        result = use_tool(params, agent)
    else:
        raise ProtocolError(METHOD_NOT_FOUND, f'There is no method {method}.', status=404)
    return {'resultType': 'complete', **result, '_meta': {f'{META}serverInfo': SERVER}}


def is_modern(method, params):
    if method == 'initialize':
        return False
    version = request.headers.get('MCP-Protocol-Version', '')
    return (
        method == 'server/discover'
        or f'{META}protocolVersion' in read_meta(params)
        or (bool(version) and version not in OLDER_VERSIONS)
    )


def read_meta(params):
    meta = params.get('_meta')
    return meta if isinstance(meta, dict) else {}


def check_modern(method, params):
    """Check what each message says about itself, in its headers and in its body."""
    meta = read_meta(params)
    version, sent = meta.get(f'{META}protocolVersion'), request.headers.get('MCP-Protocol-Version')
    if not isinstance(version, str):
        raise ProtocolError(INVALID_PARAMS, f'_meta needs {META}protocolVersion.')
    if sent != version:
        raise ProtocolError(HEADER_MISMATCH, 'The header MCP-Protocol-Version must be the version in _meta.')
    if version not in MODERN_VERSIONS:
        supported = [*MODERN_VERSIONS, *OLDER_VERSIONS]
        raise ProtocolError(UNSUPPORTED_VERSION, 'Unsupported protocol version', supported=supported, requested=version)
    if not isinstance(meta.get(f'{META}clientCapabilities'), dict):
        raise ProtocolError(INVALID_PARAMS, f'_meta needs {META}clientCapabilities.')
    if request.headers.get('Mcp-Method') != method:
        raise ProtocolError(HEADER_MISMATCH, 'The header Mcp-Method must be the method of the request.')
    if method == 'tools/call' and decode_header(request.headers.get('Mcp-Name')) != params.get('name'):
        raise ProtocolError(HEADER_MISMATCH, 'The header Mcp-Name must be the name of the tool.')


def decode_header(text):
    """Return a header's text, which is in Base64 when it has characters that headers cannot hold."""
    start, end = '=?base64?', '?='
    if text and text.startswith(start) and text.endswith(end):
        try:
            return base64.b64decode(text[len(start) : -len(end)], validate=True).decode()
        except (binascii.Error, UnicodeDecodeError):
            return None
    return text


def reply_to_older(method, params, agent):
    if method == 'initialize':
        wanted = params.get('protocolVersion')
        return {
            'protocolVersion': wanted if wanted in OLDER_VERSIONS else OLDER_VERSIONS[0],
            'capabilities': {'tools': {}},
            'serverInfo': SERVER,
            'instructions': write_instructions(agent),
        }
    if method == 'ping':
        return {}
    if method == 'tools/list':
        return list_tools(agent)
    if method == 'tools/call':
        return use_tool(params, agent)
    # Not 404, which would tell an older agent that its session has ended.
    raise ProtocolError(METHOD_NOT_FOUND, f'There is no method {method}.', status=200)


def write_instructions(agent):
    return INSTRUCTIONS if agent['can_change_stock'] else f'{INSTRUCTIONS} {NO_STOCK}'


def list_tools(agent):
    return {'tools': describe_tools(agent)}


def use_tool(params, agent):
    """Use a tool. What goes wrong with it is an answer too, so that the agent can read it and try again."""
    name, arguments = params.get('name'), params.get('arguments')
    if arguments is None:
        arguments = {}
    if not isinstance(name, str) or not isinstance(arguments, dict):
        raise ProtocolError(INVALID_PARAMS, 'A tool needs a name, and an object with its arguments.')
    is_error = False
    try:
        text = json.dumps(call_tool(name, arguments, agent), ensure_ascii=False, separators=(',', ':'))
    except UnknownToolError:
        raise ProtocolError(INVALID_PARAMS, f'There is no tool {name}.') from None
    except ToolError as error:
        text, is_error = str(error), True
    except Exception:
        current_app.logger.exception('The tool %s failed', name)
        text, is_error = 'Something went wrong in the app.', True
    return {'content': [{'type': 'text', 'text': text}], 'isError': is_error}
