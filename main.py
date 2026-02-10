from contextlib import asynccontextmanager
import fastapi
from fastapi import Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
import httpx
import argparse
import json
import time
import re
import uuid

from ascii_colors import ASCIIColors
import uvicorn

# 第一步：参数解析
parser = argparse.ArgumentParser(description='Run a proxy server with authentication and logging.')
parser.add_argument('--port', type=int, default=9600, help='Port number for the server.')
args = parser.parse_args()

re_url = 'https://xxxxx.com.cn:32280'


@asynccontextmanager
async def lifespan(app: fastapi.FastAPI):
    ASCIIColors.success('Starting up the FastAPI application...')
    ASCIIColors.info('Loading configurations...')
    ASCIIColors.warning('Ensure all dependencies are installed.')
    ASCIIColors.success('Application started successfully!')
    yield
    ASCIIColors.success('Shut down successfully!')


app = fastapi.FastAPI(lifespan=lifespan)


# 第四步：转发
def replace_headers(headers: dict):
    headers.pop('host')
    # headers.pop('authorization')
    # headers = {**headers, 'authorization': f'Bearer {api_key}'}
    return headers


def convert_tool_calls_to_openai_format(tool_call_text):
    """
    将多行 tool_call 文本转换为 OpenAI 兼容的 function call 格式

    参数:
        tool_call_text: 包含多个 <tool_call> 标签的文本

    返回:
        OpenAI 兼容的 assistant message 字典
    """
    # 正则表达式匹配 tool_call 内容
    pattern = r'<tool_call>\s*(.*?)\s*</tool_call>'
    matches = re.findall(pattern, tool_call_text, re.DOTALL)

    if not matches:
        return None

    tool_calls = []

    for index, match in enumerate(matches):
        try:
            # 解析 JSON
            tool_data = json.loads(match)
            name = tool_data.get('name', '')
            arguments = tool_data.get('arguments', {})

            # 生成唯一 ID
            call_id = f'call_{uuid.uuid4().hex[:8]}'

            # 构建 function call 结构
            tool_call = {'id': call_id, 'index': index, 'type': 'function', 'function': {'name': name, 'arguments': json.dumps(arguments, ensure_ascii=False)}}

            tool_calls.append(tool_call)

        except json.JSONDecodeError as e:
            print(f'解析 JSON 失败: {e}')
            continue

    # 构建完整的 assistant message
    assistant_message = {'role': 'assistant', 'tool_calls': tool_calls}

    return assistant_message


@app.api_route(
    '/{full_path:path}',
    methods=['GET', 'POST', 'PUT', 'DELETE'],
    include_in_schema=False,
)
async def proxy(request: Request, full_path: str):
    print(f'Proxy function called with path: {full_path}')
    method = request.method
    headers = dict(request.headers)
    body = await request.json() if method == 'POST' and request.headers.get('Content-Type', '') == 'application/json' else None
    url = f'{re_url}/{full_path}'
    print(f'Forwarding request to: {url}')
    headers = replace_headers(headers)
    # 是否请求流式
    stream = body and 'stream' in body and body['stream']
    proxy_start_time = time.time()

    if not stream:
        async with httpx.AsyncClient(
            http2=True,
            limits=httpx.Limits(max_connections=200, max_keepalive_connections=50),
            trust_env=False,
        ) as client:
            request_start_time = time.time()
            if method == 'GET':
                response = await client.get(url, headers=headers)
            elif method == 'POST':
                response = await client.post(url, headers=headers, json=body)
            request_end_time = time.time()
            print(f'Sync HTTP request time: {request_end_time - request_start_time} seconds')
            proxy_end_time = time.time()
            print(f'Sync Proxy function processing time: {proxy_end_time - proxy_start_time} seconds')
            try:
                if response.content:
                    return JSONResponse(content=response.json(), status_code=response.status_code)
                else:
                    return Response(content='', status_code=response.status_code, media_type='text/plain')
            except json.decoder.JSONDecodeError:
                return Response(
                    content=response.text,
                    status_code=response.status_code,
                    media_type='text/plain',
                )
    else:

        def get_delta_content(chunk: bytes):
            delta_content = None
            try:
                json_str = chunk.decode('utf-8').replace('data:', '')
                json_data = json.loads(json_str)
                try:
                    for i in json_data['choices']:
                        try:
                            if delta_content is None:
                                delta_content = i['delta']['content']
                            else:
                                delta_content += i['delta']['content']
                        except:
                            ...
                except:
                    ...
            except:
                ...
            return delta_content

        async def stream_response():
            async with httpx.AsyncClient(
                http2=True,
                limits=httpx.Limits(max_connections=200, max_keepalive_connections=50),
                trust_env=False,
            ) as client:
                request_start_time = time.time()
                confirm_fc = False
                confirm_not_fc = False
                async with client.stream(method, url, headers=headers, json=body, timeout=None) as response:
                    buffer_bytes_content = []  # 内容二进制缓冲区
                    buffer_data_content = ''  # 内容字符缓冲区
                    fc_chars = '<tool_call>'
                    async for chunk_multi in response.aiter_bytes():
                        for chunk in chunk_multi.split(b'\n\n')[:-1]:
                            chunk = chunk + b'\n\n'
                            # 提取内容
                            delta_content = get_delta_content(chunk)
                            # 判断是不是内容sse报文，如是则缓存字符，如不是直接发送
                            if delta_content is not None:
                                buffer_data_content += delta_content
                            else:
                                # fc收尾工作，一次性把fc发出去
                                if confirm_fc and buffer_data_content:
                                    last_data_sse = buffer_bytes_content[-1]
                                    json_data = json.loads(last_data_sse.decode('utf-8').replace('data:', ''))
                                    choice = json_data['choices'][0]
                                    choice['delta'] = convert_tool_calls_to_openai_format(buffer_data_content)
                                    json.loads(last_data_sse.decode('utf-8').replace('data:', ''))['choices'] = [choice]
                                    yield f'data: {json.dumps(json_data)} \n\n'.encode('utf-8')
                                    buffer_data_content = ''
                                # 如果大模型响应的非常短，都没达到判断fc的长度
                                if not confirm_fc and not confirm_not_fc:
                                    yield b''.join(buffer_bytes_content)
                                    buffer_bytes_content.clear()
                                # 修复模型bug，tool_call提前结束
                                json_str = chunk.decode('utf-8').replace('data:', '')
                                if '[DONE]' not in json_str:
                                    # 发送功能性报文
                                    json_data = json.loads(json_str)
                                    if 'choices' in json_data and len(json_data['choices']) > 0 and json_data['choices'][0]['finish_reason'] == 'stop' and confirm_fc:
                                        json_data['choices'][0]['finish_reason'] = 'tool_calls'
                                        yield f'data: {json.dumps(json_data)} \n\n'.encode('utf-8')
                                    else:
                                        yield chunk
                                else:
                                    # 发送[DONE]
                                    yield chunk
                            # 未满足比较特征标准，不能直接发送内容sse报文
                            if delta_content is not None:
                                if confirm_not_fc:  # 确认不是fc，直接返回
                                    yield chunk
                                else:
                                    buffer_bytes_content.append(chunk)
                                    if len(buffer_data_content) < len(fc_chars) or confirm_fc:
                                        pass
                                    else:
                                        if fc_chars in buffer_data_content:  # 一但发现预缓存字符中出现fc调用，马上拦截所有内容sse报文
                                            print('Receive tool_call')
                                            confirm_fc = True
                                        else:  # 没有发现fc标志，发送缓存的内容sse报文
                                            yield b''.join(buffer_bytes_content)
                                            confirm_not_fc = True
                request_end_time = time.time()
                print(f'Async HTTP request time: {request_end_time - request_start_time} seconds')
            proxy_end_time = time.time()
            print(f'Async Proxy function processing time: {proxy_end_time - proxy_start_time} seconds')

        return StreamingResponse(stream_response(), media_type='text/event-stream')


if __name__ == '__main__':
    uvicorn.run(app, host='0.0.0.0', port=args.port)
