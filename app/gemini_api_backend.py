"""Gemini API agent with local MCP tool execution and no action replay/fallback."""
import asyncio, concurrent.futures, hashlib, json, logging, re, threading, time
from contextlib import AsyncExitStack
from pathlib import Path
from urllib.parse import quote
import httpx
from ai_backend_settings import config, credentials, optional_mcp_connection, api_provider

ROOT = Path(__file__).resolve().parent
BASE = 'https://generativelanguage.googleapis.com/v1beta'
CORE_TOOLS = ('ha_search', 'ha_get_state', 'ha_get_device', 'ha_call_service', 'ha_list_floors_areas', 'ha_get_skill_guide')
_lock = threading.RLock()
_runtime = None


class GeminiAPIError(RuntimeError):
    """Safe provider error carrying only numeric status and mapped public code."""
    def __init__(self, status, body=None):
        self.status_code = status
        self.body = body if isinstance(body, dict) else {}
        self.code = self._map(status, self.body)
        super().__init__('Gemini API request failed')

    @staticmethod
    def _map(status, body):
        error = body.get('error') if isinstance(body.get('error'), dict) else {}
        message = str(error.get('message', '')).lower()
        status_text = str(error.get('status', '')).upper()
        if status == 400 and ('api key' in message or 'api_key' in message):
            return 'invalid_api_key'
        if status in (401, 403):
            return 'invalid_api_key'
        if status == 404:
            return 'model_not_found'
        if status == 429:
            return 'rate_limit_exceeded'
        if status == 400 and status_text == 'INVALID_ARGUMENT' and 'model' in message and 'not found' in message:
            return 'model_not_found'
        return None


def _decode(response):
    try:
        body = response.json()
    except ValueError:
        body = {}
    if response.status_code >= 400:
        raise GeminiAPIError(response.status_code, body)
    if not isinstance(body, dict):
        raise RuntimeError('Invalid Gemini API response')
    return body


def _client(key):
    return httpx.AsyncClient(base_url=BASE, headers={'x-goog-api-key': key}, trust_env=False,
                             timeout=httpx.Timeout(30, connect=5))


def _model_path(model, suffix=''):
    if not isinstance(model, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,99}', model):
        raise ValueError('Invalid Gemini model')
    return '/models/' + quote(model, safe='-._~') + suffix


def model_exists(model):
    return re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,99}', model) is not None


# Gemini function declarations accept an OpenAPI subset, not full JSON Schema.
_SCHEMA_KEYS = {'type', 'description', 'enum', 'items', 'properties', 'required', 'nullable',
                'minimum', 'maximum', 'minItems', 'maxItems', 'format'}


def clean_schema(node):
    if not isinstance(node, dict):
        return {'type': 'string'}
    for union in ('anyOf', 'oneOf'):
        if isinstance(node.get(union), list):
            options = [item for item in node[union] if isinstance(item, dict)]
            non_null = [item for item in options if item.get('type') != 'null']
            if non_null:
                merged = clean_schema(non_null[0])
                if any(item.get('type') == 'null' for item in options):
                    merged['nullable'] = True
                if isinstance(node.get('description'), str):
                    merged.setdefault('description', node['description'])
                return merged
    result = {}
    for key, value in node.items():
        if key not in _SCHEMA_KEYS:
            continue
        if key == 'type':
            if isinstance(value, list):
                non_null = [item for item in value if isinstance(item, str) and item != 'null']
                result['type'] = non_null[0] if non_null else 'string'
                if 'null' in value:
                    result['nullable'] = True
            elif isinstance(value, str):
                result['type'] = value
        elif key == 'properties' and isinstance(value, dict):
            result['properties'] = {name: clean_schema(spec) for name, spec in value.items() if isinstance(name, str)}
            if result['properties']:
                result['propertyOrdering'] = list(result['properties'])
        elif key == 'items':
            result['items'] = clean_schema(value)
        elif key == 'required' and isinstance(value, list):
            result['required'] = [item for item in value if isinstance(item, str)]
        elif key == 'enum' and isinstance(value, list):
            result['enum'] = [item for item in value if isinstance(item, (str, int, float, bool))]
        elif key == 'nullable' and isinstance(value, bool):
            result['nullable'] = value
        elif key in ('minimum', 'maximum', 'minItems', 'maxItems') and isinstance(value, (int, float)) and type(value) is not bool:
            result[key] = value
        elif key in ('description', 'format') and isinstance(value, str):
            result[key] = value[:2000]
    if 'type' not in result:
        if 'properties' in result:
            result['type'] = 'object'
        elif 'items' in result:
            result['type'] = 'array'
        else:
            result['type'] = 'string'
    if result.get('type') == 'array' and 'items' not in result:
        result['items'] = {'type': 'string'}
    if result.get('type') == 'object' and 'properties' not in result:
        result.pop('propertyOrdering', None)
    return result


def function_declaration(tool):
    return {'name': tool.name, 'description': (tool.description or tool.name)[:2000],
            'parameters': clean_schema(tool.inputSchema or {'type': 'object'})}


DISCOVER_DECLARATION = {'name': 'ha_discover_tools',
                        'description': 'Find additional Home Assistant MCP tools. Use English keywords or an exact tool name; empty query lists names. No device action is executed. Returned matching tools become callable on the next step.',
                        'parameters': {'type': 'object', 'properties': {'query': {'type': 'string'}},
                                       'required': ['query'], 'additionalProperties': False}}


def _contents(messages):
    result = []
    for item in messages:
        if not isinstance(item, dict) or item.get('role') not in ('user', 'assistant') or not isinstance(item.get('content'), str):
            raise ValueError('Invalid messages')
        result.append({'role': 'model' if item['role'] == 'assistant' else 'user',
                       'parts': [{'text': item['content']}]})
    return result


def thinking_config(options, preferences):
    model = options.get('model', '')
    effort = preferences.get('reasoning_effort', 'low')
    if isinstance(model, str) and model.startswith('gemini-3'):
        return {'thinkingLevel': {'low': 'minimal', 'medium': 'low', 'high': 'medium'}.get(effort, 'minimal')}
    if isinstance(model, str) and model.startswith('gemini-2.5-flash'):
        return {'thinkingBudget': {'low': 0, 'medium': 1024, 'high': 8192}.get(effort, 0)}
    if isinstance(model, str) and model.startswith('gemini-2.5-pro'):
        return {'thinkingBudget': {'low': 128, 'medium': 2048, 'high': 8192}.get(effort, 128)}
    return None


def response_object(output):
    if isinstance(output, dict):
        return output
    if isinstance(output, str):
        try:
            parsed = json.loads(output)
            if isinstance(parsed, dict):
                return parsed
        except ValueError:
            pass
        return {'result': output[:48000]}
    return {'result': output}


async def run_turn(client, session, available, options, instructions, messages, preferences, stats, cancel_check=None):
    def cancelled():
        if cancel_check is not None and cancel_check():
            from voice_agent_budget import VoiceTurnCancelled
            raise VoiceTurnCancelled()
    from openai_api_backend import discover, tool_text, tool_failed
    from jsonschema import validate
    by_name = {tool.name: tool for tool in available}
    active = {name for name in CORE_TOOLS if name in by_name}
    executed = {}
    contents = _contents(messages)
    generation = {'maxOutputTokens': 2048}
    thought = thinking_config(options, preferences)
    if thought is not None:
        generation['thinkingConfig'] = thought
    request_path = _model_path(options['model'], ':generateContent')
    for _ in range(7):
        cancelled()
        declarations = [function_declaration(by_name[name]) for name in sorted(active)]
        declarations.append({**DISCOVER_DECLARATION,
                             'parameters': clean_schema(DISCOVER_DECLARATION['parameters'])})
        payload = {'systemInstruction': {'parts': [{'text': instructions}]}, 'contents': contents,
                   'tools': [{'functionDeclarations': declarations}], 'generationConfig': generation}
        try:
            response = await client.post(request_path, json=payload)
        except (httpx.ReadError, httpx.RemoteProtocolError):
            if stats['action_started']:
                raise
            response = await client.post(request_path, json=payload)
        stats['api_requests'] += 1
        cancelled()
        data = _decode(response)
        usage = data.get('usageMetadata')
        if isinstance(usage, dict):
            stats['input_tokens'] += int(usage.get('promptTokenCount') or 0)
            stats['output_tokens'] += int(usage.get('candidatesTokenCount') or 0)
            stats['cached_input_tokens'] += int(usage.get('cachedContentTokenCount') or 0)
        candidates = data.get('candidates')
        if not isinstance(candidates, list) or not candidates:
            from api_provider_errors import ResponseFailure
            blocked = (data.get('promptFeedback') or {}).get('blockReason') if isinstance(data.get('promptFeedback'), dict) else None
            if blocked:
                raise ResponseFailure('content_blocked')
            raise RuntimeError('Incomplete Gemini API response')
        candidate = candidates[0] if isinstance(candidates[0], dict) else {}
        content = candidate.get('content') if isinstance(candidate.get('content'), dict) else {}
        parts = content.get('parts') if isinstance(content.get('parts'), list) else []
        calls = [part['functionCall'] for part in parts if isinstance(part, dict) and isinstance(part.get('functionCall'), dict)]
        if not calls:
            finish = candidate.get('finishReason')
            if finish not in (None, 'STOP', 'MAX_TOKENS'):
                from api_provider_errors import ResponseFailure
                raise ResponseFailure('content_blocked')
            text = ''.join(part.get('text', '') for part in parts
                           if isinstance(part, dict) and isinstance(part.get('text'), str) and not part.get('thought')).strip()
            if not text or len(text) > 12000:
                raise RuntimeError('Invalid Gemini API answer')
            return text
        contents.append({'role': 'model', 'parts': parts})
        response_parts = []
        for call in calls:
            cancelled()
            stats['tool_calls'] += 1
            if stats['tool_calls'] > 12:
                raise RuntimeError('Tool budget exceeded')
            name = call.get('name')
            args = call.get('args', {})
            if not isinstance(args, dict) or not isinstance(name, str):
                raise ValueError('Invalid tool arguments')
            if name == 'ha_discover_tools':
                query = args.get('query', '')
                found = discover(available, query)
                active.update(tool.name for tool in found)
                output = {'available_tools': [{'name': tool.name, 'description': (tool.description or '')[:220]} for tool in available]} if not query else {'enabled_tools': [tool.name for tool in found]}
            else:
                if name not in active:
                    raise ValueError('Tool not enabled')
                tool = by_name[name]
                try:
                    validate(args, tool.inputSchema)
                except Exception:
                    output = {'error': 'invalid_arguments'}
                    response_parts.append({'functionResponse': {'name': name, 'response': output}})
                    continue
                read_only = getattr(getattr(tool, 'annotations', None), 'readOnlyHint', False) is True
                signature = name + '|' + json.dumps(args, sort_keys=True, separators=(',', ':'))
                if not read_only and signature in executed:
                    output = executed[signature]
                else:
                    stats['action_started'] = stats['action_started'] or not read_only
                    cancelled()
                    started = time.monotonic()
                    result = await session.call_tool(name, args)
                    stats['mcp_seconds'] += time.monotonic() - started
                    failed = tool_failed(result)
                    stats['tools'].append({'type': 'mcp_tool_call', 'server': 'home-assistant', 'tool': name,
                                           'status': 'failed' if failed else 'completed'})
                    output = tool_text(result)
                    if failed:
                        recoverable = read_only or 'VALIDATION_FAILED' in output or 'Unknown command' in output
                        if not recoverable:
                            raise RuntimeError('MCP tool reported an error')
                    elif not read_only:
                        executed[signature] = output
            response_parts.append({'functionResponse': {'name': name, 'response': response_object(output)}})
        contents.append({'role': 'user', 'parts': response_parts})
    raise RuntimeError('API round budget exceeded')


class Runtime:
    def __init__(self, key, connection, backend='gemini'):
        self.backend = 'gemini'
        self.key = key
        self.connection = connection
        self.requests = None
        self.loop = None
        self.closed = False
        self.last_used = time.monotonic()
        self.ready = threading.Event()
        self.pending_lock = threading.Lock()
        self.pending = set()
        self.thread = threading.Thread(target=self._thread, name='gemini-mcp-agent', daemon=True)
        self.thread.start()

    def _thread(self):
        try:
            asyncio.run(self._serve())
        except (Exception, asyncio.CancelledError):
            logging.warning('[gemini-agent] connection closed; details omitted')
        finally:
            with self.pending_lock:
                self.closed = True
                pending = list(self.pending)
            self.ready.set()
            for future in pending:
                if not future.done():
                    future.set_exception(RuntimeError('API worker closed'))

    async def _serve(self):
        from openai_api_backend import connect_mcp
        self.loop = asyncio.get_running_loop()
        self.requests = asyncio.Queue()
        self.ready.set()
        if self.closed:
            return
        for name in ('httpx', 'httpcore', 'mcp.client.streamable_http'):
            logging.getLogger(name).setLevel(logging.CRITICAL)
        async with AsyncExitStack() as stack:
            client = await stack.enter_async_context(_client(self.key))
            session = None
            tools = None
            if self.connection:
                try:
                    async with asyncio.timeout(12):
                        session, tools = await connect_mcp(stack, self.connection)
                except Exception:
                    session = None
                    tools = None
            while True:
                request = await self.requests.get()
                if request is None:
                    return
                options, instructions, messages, preferences, stats, future = request
                if future.cancelled():
                    continue
                try:
                    async with asyncio.timeout(45):
                        if session is None and self.connection:
                            session, tools = await connect_mcp(stack, self.connection)
                        if not self.connection:
                            tools = []
                        task = asyncio.create_task(run_turn(client, session, tools, options, instructions, messages, preferences, stats,
                                                            cancel_check=getattr(future, 'voice_cancel_check', None)))
                        def cancel_task(done, task=task):
                            if done.cancelled() and not self.loop.is_closed():
                                try:
                                    self.loop.call_soon_threadsafe(task.cancel)
                                except RuntimeError:
                                    pass
                        future.add_done_callback(cancel_task)
                        result = await task
                    if not future.done():
                        future.set_result(result)
                except asyncio.CancelledError:
                    self.closed = True
                    if not future.done():
                        future.cancel()
                    return
                except Exception as error:
                    self.closed = True
                    if not future.done():
                        future.set_exception(error)
                    return

    def ask(self, *args):
        from voice_agent_budget import check_cancelled, current_cancellation, VoiceTurnCancelled
        check_cancelled()
        self.last_used = time.monotonic()
        if not self.ready.wait(5):
            raise RuntimeError('API worker did not initialize')
        future = concurrent.futures.Future()
        future.voice_cancel_check = current_cancellation()
        with self.pending_lock:
            if self.closed:
                raise RuntimeError('API worker closed')
            self.pending.add(future)
        def remove(done):
            with self.pending_lock:
                self.pending.discard(done)
        future.add_done_callback(remove)
        try:
            self.loop.call_soon_threadsafe(self.requests.put_nowait, (*args, future))
        except RuntimeError:
            future.set_exception(RuntimeError('API worker closed'))
        deadline = time.monotonic() + 55
        try:
            while True:
                check_cancelled()
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self.close()
                    raise concurrent.futures.TimeoutError()
                try:
                    result = future.result(timeout=min(.05, remaining))
                except concurrent.futures.TimeoutError:
                    if future.done():
                        self.close()
                        raise
                    continue
                check_cancelled()
                return result
        except VoiceTurnCancelled:
            future.cancel()
            self.close()
            raise

    def close(self):
        self.closed = True
        if self.loop and self.requests is not None and not self.loop.is_closed():
            try:
                self.loop.call_soon_threadsafe(self.requests.put_nowait, None)
            except RuntimeError:
                pass
        if threading.current_thread() is not self.thread:
            self.thread.join(timeout=3)


def runtime(root, backend=None):
    global _runtime
    provider = api_provider(backend or config(root)['backend'])
    key = credentials(root, provider)
    connection = optional_mcp_connection(root)
    if not key:
        raise ValueError('Selected provider API key missing')
    identity = hashlib.sha256(json.dumps([provider, key, connection], sort_keys=True).encode()).hexdigest()
    with _lock:
        if _runtime is None or _runtime[0] != identity or _runtime[1].closed or time.monotonic() - _runtime[1].last_used > 1800:
            if _runtime:
                _runtime[1].close()
            _runtime = (identity, Runtime(key, connection, backend=provider))
        return _runtime[1]


def warm(root=ROOT):
    def prime():
        try:
            if config(root)['backend'] == 'gemini' and credentials(root, 'gemini'):
                runtime(root, backend='gemini')
        except Exception:
            pass
    threading.Thread(target=prime, name='gemini-prewarm', daemon=True).start()


def answer(question, history=None, backend=None):
    from voice_agent_budget import check_cancelled, VoiceTurnCancelled
    check_cancelled()
    if not isinstance(question, str) or not question.strip():
        raise ValueError('Expected nonempty question')
    started = time.monotonic()
    stats = {'api_requests': 0, 'tool_calls': 0, 'input_tokens': 0, 'output_tokens': 0, 'cached_input_tokens': 0, 'mcp_seconds': 0.0, 'tools': [], 'action_started': False}
    options = config(ROOT, backend or 'gemini'); success = False; engine = None
    try:
        from openai_api_backend import prompt
        instructions, messages, preferences = prompt(ROOT, question, history)
        engine = runtime(ROOT, backend='gemini')
        result = engine.ask(options, instructions, messages, preferences, stats)
        success = True
        from api_provider_errors import record
        record(ROOT, 'gemini', expected_key=getattr(engine, 'key', None))
        return result
    except VoiceTurnCancelled:
        raise
    except Exception as error:
        from api_provider_errors import classify, record
        from openai_api_backend import localized_error
        details = classify(error, 'gemini')
        stats.update(details)
        stats['action_unconfirmed'] = stats['action_started']
        if engine is not None:
            record(ROOT, 'gemini', details, expected_key=getattr(engine, 'key', None))
        logging.warning('[api-agent] request failed provider=gemini code=%s error_type=%s http_status=%s action_started=%s', details['error_code'], type(error).__name__, details.get('http_status'), stats['action_started'])
        return localized_error(ROOT, error, stats['action_started'], 'gemini')
    finally:
        from privacy import metric
        metric(ROOT, 'codex', {**{k: v for k, v in stats.items() if k != 'action_started'}, 'backend': 'gemini', 'model': options['model'],
                               'transport': 'generate_content_local_mcp', 'elapsed_seconds': round(time.monotonic() - started, 3), 'success': success})


def check_connection(root, options=None, key=None, connection=None):
    options = options or config(root)
    provider = api_provider(options.get('backend'))
    key = key or credentials(root, provider)
    connection = connection or optional_mcp_connection(root)
    if not key:
        raise ValueError('Podaj klucz API wybranego dostawcy w panelu.')
    async def check():
        from openai_api_backend import connect_mcp
        for name in ('httpx', 'httpcore', 'mcp.client.streamable_http'):
            logging.getLogger(name).setLevel(logging.CRITICAL)
        async with asyncio.timeout(18):
            async with AsyncExitStack() as stack:
                client = await stack.enter_async_context(_client(key))
                response = await client.get(_model_path(options['model']))
                _decode(response)
                tools = []
                if connection:
                    _, tools = await connect_mcp(stack, connection)
                fingerprint = hashlib.sha256(json.dumps([options['model'], key, connection or {}], sort_keys=True, separators=(',', ':')).encode()).hexdigest()
                return {'ok': True, 'checked_at': time.time(), 'model': options['model'], 'mcp_tools': len(tools),
                        'read_only_test': True, 'provider': 'gemini', 'fingerprint': fingerprint}
    try:
        return asyncio.run(check())
    except ImportError:
        raise ValueError('Brak bibliotek API lub MCP na serwerze.') from None
    except (Exception, asyncio.CancelledError) as error:
        from api_provider_errors import message as provider_message, record, classify
        if key == credentials(root, provider):
            record(root, provider, classify(error, provider), expected_key=key)
        raise ValueError(provider_message(error, provider)) from None


def close():
    global _runtime
    with _lock:
        if _runtime:
            _runtime[1].close()
            _runtime = None
