"""Local CPU classification followed by bounded, opt-in API fallback."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import json
import math
import os
from pathlib import Path
import re

import httpx

from . import local_onnx
from .cascade_response import INSTRUCTIONS, SCHEMA, _CONTACT, unpack

PROJECT_ENV = Path(__file__).resolve().parents[4] / '.env'
ENV_NAMES = ('CSU_LLM_BASE_URL', 'CSU_LLM_API_KEY', 'CSU_LLM_MODEL',
             'CSU_LLM_TIMEOUT_SECONDS', 'CSU_LLM_BATCH_TIMEOUT_SECONDS')
UNCERTAIN = '本地模型置信度不足，待复核。'
FALLBACK = '兜底分类未取得可靠结果，待复核。'
MAX_INPUT_CHARS = 6500
MAX_RESPONSE_BYTES = 65536
MAX_ENV_BYTES = 65536


@dataclass(frozen=True)
class Config:
    endpoint: str
    api_key: str = field(repr=False)
    model: str
    timeout: float
    batch_timeout: float


def _dotenv_missing(existing):
    """Parse only our whitelist as literal data; never modify process environment."""
    if all(name in existing for name in ENV_NAMES):
        return {}
    try:
        with PROJECT_ENV.open('rb') as stream:
            data = stream.read(MAX_ENV_BYTES + 1)
    except FileNotFoundError:
        return {}
    if len(data) > MAX_ENV_BYTES:
        raise ValueError('配置文件过大')
    values = {}
    for line in data.decode('utf-8-sig').splitlines():
        match = re.fullmatch(r'\s*(?:export\s+)?([A-Za-z_][A-Za-z_0-9]*)\s*=\s*(.*?)\s*', line)
        if not match:
            continue
        name, raw = match.groups()
        if name not in ENV_NAMES or name in existing:
            continue
        if raw.startswith(('"', "'")):
            end = raw.find(raw[0], 1)
            if end < 0 or (raw[end + 1:].strip() and not raw[end + 1:].lstrip().startswith('#')):
                raise ValueError('配置引号无效')
            value = raw[1:end]
        else:
            value = re.split(r'\s+#', raw, maxsplit=1)[0].strip()
        values[name] = value
    return values


def _config():
    values = {name: os.environ[name] for name in ENV_NAMES if name in os.environ}
    values = _dotenv_missing(values) | values

    def text(name, limit):
        value = values.get(name, '').strip()
        if not value or len(value) > limit or any(ord(c) < 32 or ord(c) == 127 for c in value):
            raise ValueError('配置项无效')
        return value

    base = text('CSU_LLM_BASE_URL', 2048)
    if base.rstrip('/') != 'https://api.chat.csu.edu.cn/v1':
        raise ValueError('兜底仅接受学校官方 HTTPS 接口')
    api_key = text('CSU_LLM_API_KEY', 4096)
    if not api_key.isascii() or any(c.isspace() for c in api_key):
        raise ValueError('凭据格式无效')

    def seconds(name, default, maximum):
        value = float(values.get(name, default))
        if not math.isfinite(value) or not 0 < value <= maximum:
            raise ValueError('时限必须为范围内的有限正数')
        return value

    return Config(base.rstrip('/') + '/chat/completions', api_key, text('CSU_LLM_MODEL', 256),
                  seconds('CSU_LLM_TIMEOUT_SECONDS', '30', 300),
                  seconds('CSU_LLM_BATCH_TIMEOUT_SECONDS', '60', 600))


def _passages(payload):
    rows = [('title', payload.get('title', ''))]
    if payload.get('body_status') not in ('title_only', 'unavailable', 'restricted', 'login_required'):
        segments = [(seg['location'], seg['text']) for seg in payload.get('segments', [])
                    if seg.get('text') and seg.get('location')]
        rows.extend(segments or [(None, payload.get('content', ''))])
    remaining = MAX_INPUT_CHARS
    result = []
    for location, value in rows:
        if remaining <= 0 or len(result) >= 64:
            break
        text = _CONTACT.sub('〔已隐去〕', value.strip())
        if len(text) > remaining:
            head = (remaining - 3) * 3 // 4
            tail = remaining - 3 - head
            text = text[:head] + ' … ' + (text[-tail:] if tail else '') if remaining >= 4 else text[:remaining]
        if text:
            result.append((location, text))
            remaining -= len(text)
    return result


def _json(value):
    def pairs(items):
        result = {}
        for key, item in items:
            if key in result:
                raise ValueError('重复 JSON 字段')
            result[key] = item
        return result

    def invalid_constant(value):
        raise ValueError('非有限 JSON 数字')

    return json.loads(value, object_pairs_hook=pairs, parse_constant=invalid_constant)


def _prediction(body, passages, api_key):
    outer = _json(body)
    if not isinstance(outer, dict) or not isinstance(outer.get('choices'), list) or len(outer['choices']) != 1:
        raise ValueError('响应结构无效')
    choice = outer['choices'][0]
    if (not isinstance(choice, dict) or type(choice.get('index')) is not int or choice['index'] != 0
            or choice.get('finish_reason') != 'stop'):
        raise ValueError('响应未完整结束')
    message = choice.get('message')
    if (not isinstance(message, dict) or message.get('role') != 'assistant'
            or not isinstance(message.get('content'), str) or message.get('refusal')
            or message.get('tool_calls') or message.get('function_call')):
        raise ValueError('响应消息无效')
    value = _json(message['content'])
    if (not isinstance(value, dict) or set(value) != {'items'} or not isinstance(value['items'], list)
            or len(value['items']) != 1):
        raise ValueError('判定结构无效')
    item = value['items'][0]
    required = {'index', 'reason', 'passage', 'quote', 'relation', 'label'}
    if not isinstance(item, dict) or set(item) != required:
        raise ValueError('判定字段无效')
    if (any(not isinstance(item[name], str) for name in ('reason', 'quote', 'relation', 'label'))
            or not 1 <= len(item['reason'].strip()) <= 280 or not 2 <= len(item['quote'].strip()) <= 12
            or api_key in item['reason'] or any(ord(c) < 32 for c in item['reason'])):
        raise ValueError('判定文字无效')
    # Reuse only the pure, grounded classification contract. No hosted CLI call
    # or CSU-only source-host restriction is part of this API implementation.
    result = unpack([item], [passages])[0]
    if item['quote'].strip() not in passages[item['passage']][1]:
        raise ValueError('引文不是原文的连续片段')
    return result


async def _request(client, config, passages, deadline):
    remaining = min(config.timeout, deadline - asyncio.get_running_loop().time())
    if remaining <= 0:
        raise TimeoutError
    article = {'index': 0, '原文': [{'passage': index, 'text': text}
                               for index, (_, text) in enumerate(passages)]}
    instruction = (INSTRUCTIONS + '\n只输出一个符合以下契约的 JSON 对象，不要 Markdown 围栏或额外文字。'
                   'items 必须恰含当前文章的一项判定，index 为 0。\n' + json.dumps(SCHEMA, ensure_ascii=False))
    payload = dict(model=config.model, messages=[
        {'role': 'system', 'content': instruction},
        {'role': 'user', 'content': json.dumps([article], ensure_ascii=False)},
    ], max_tokens=512, stream=False)
    data = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    if len(data) > 65536:
        raise ValueError('输入过长')
    timeout = httpx.Timeout(remaining, connect=min(2., remaining))
    async with client.stream('POST', config.endpoint, content=data,
            headers={'Authorization': 'Bearer ' + config.api_key, 'Content-Type': 'application/json',
                     'Accept-Encoding': 'identity'}, timeout=timeout) as response:
        if response.status_code != 200:
            raise ValueError('接口未成功返回')
        # Reject compression rather than allowing decompression to allocate an
        # unbounded body before the byte limit can be checked.
        if response.headers.get('content-encoding', 'identity').lower() != 'identity':
            raise ValueError('不支持压缩响应')
        length = response.headers.get('content-length')
        if length is not None and (not length.isdecimal() or int(length) > MAX_RESPONSE_BYTES):
            raise ValueError('响应过长')
        body = bytearray()
        async for chunk in response.aiter_bytes():
            if len(body) + len(chunk) > MAX_RESPONSE_BYTES:
                raise ValueError('响应过长')
            body.extend(chunk)
    return _prediction(body, passages, config.api_key)


async def _fallbacks(payloads, indices, results, config):
    deadline = asyncio.get_running_loop().time() + config.batch_timeout
    semaphore = asyncio.Semaphore(4)
    async with httpx.AsyncClient(follow_redirects=False, trust_env=False,
            limits=httpx.Limits(max_connections=4, max_keepalive_connections=4)) as client:
        async def one(index):
            try:
                # The wall-clock deadline covers waiting for a slot, connecting,
                # headers and the entire response stream, not just idle reads.
                item_deadline = min(deadline, asyncio.get_running_loop().time() + config.timeout)
                async with asyncio.timeout_at(item_deadline):
                    async with semaphore:
                        passages = _passages(payloads[index])
                        results[index] = await _request(client, config, passages, item_deadline)
            except Exception:
                # Never expose exception text, credentials or upstream bodies.
                results[index] = ('review', None, FALLBACK, results[index][3])
        await asyncio.gather(*(one(index) for index in indices))


def _run(payloads, indices, results, config):
    def run():
        asyncio.run(_fallbacks(payloads, indices, results, config))
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        run()
    else:
        # Keep the public synchronous decision contract callable from async
        # applications without nesting event loops or leaving tasks behind.
        with ThreadPoolExecutor(max_workers=1) as pool:
            pool.submit(run).result()


def classify_batch(payloads):
    payloads = list(payloads)
    results = local_onnx.classify_batch(payloads)
    indices = [index for index, (payload, prediction) in enumerate(zip(payloads, results, strict=True))
               if prediction[0] == 'review' and prediction[2] == UNCERTAIN and local_onnx.readable_input(payload)]
    if not indices:
        return results
    try:
        _run(payloads, indices, results, _config())
    except Exception:
        # Invalid configuration or a client setup error still preserves all
        # direct results and any fallback results completed before the failure.
        for index in indices:
            if results[index][0] == 'review':
                results[index] = ('review', None, FALLBACK, results[index][3])
    return results
