#!/usr/bin/env python3
"""
stub_model.py — a fake LLM server that records what an agent harness sends.

Speaks just enough of two protocols for a harness to complete one turn:
  Anthropic Messages API   POST /v1/messages              (Claude Code)
  OpenAI Chat Completions  POST /v1/chat/completions      (pi)

Every request is appended as one JSON line ({"path", "body"}) to the record
file, and answered, streamed (SSE) when the request asks for it. By default the
answer is a fixed text reply. A script of replies can be given instead: each
model request takes the next one, a text (str) or a tool call
({"tool": name, "input": {...}}), and the fixed reply follows once the script
runs out. A scripted tool call is how a recording captures what the harness
sends back for it. For a session, a reply function can be given instead: it gets each
request body and returns the reply text, or None for the fixed reply.

With a raw directory, every request is also saved there exactly as it arrived, one file per
request numbered in arrival order (0000.http, 0001.http, ...): the request line, the headers and
the body, byte for byte, before anything here parses them. The Nth line of the record file and
the Nth raw file are the same request.
Nothing here is a model: the recorded request bodies are the
point, because they show exactly what context the harness built, including
anything a hook added.

Standalone use:
  python3 eval/harness/stub_model.py --port 8765 --record /tmp/requests.jsonl [--raw /tmp/raw]
"""

import argparse
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPLY = 'stub reply'
MODEL = 'stub-model'


def anthropic_content(reply) -> tuple[list[dict], str]:
    if isinstance(reply, dict):
        return [{'type': 'tool_use', 'id': reply.get('id', 'toolu_stub'), 'name': reply['tool'], 'input': reply['input']}], 'tool_use'
    return [{'type': 'text', 'text': reply}], 'end_turn'


def message_id(reply) -> str:
    """msg_stub for a plain reply. A scripted tool call (in a session) gets its own id: Claude Code
    merges responses that share a message id into one assistant message."""
    return f"msg_stub_{reply['id']}" if isinstance(reply, dict) and 'id' in reply else 'msg_stub'


def anthropic_message(model: str, reply=REPLY) -> dict:
    content, stop = anthropic_content(reply)
    return {
        'id': message_id(reply), 'type': 'message', 'role': 'assistant', 'model': model,
        'content': content, 'stop_reason': stop, 'stop_sequence': None,
        'usage': {'input_tokens': 1, 'output_tokens': 2},
    }


def anthropic_events(model: str, reply=REPLY) -> list[tuple[str, dict]]:
    content, stop = anthropic_content(reply)
    start = {**anthropic_message(model, reply), 'content': [], 'stop_reason': None}
    block = content[0]
    if block['type'] == 'tool_use':
        opening = {**block, 'input': {}}
        delta = {'type': 'input_json_delta', 'partial_json': json.dumps(block['input'])}
    else:
        opening = {'type': 'text', 'text': ''}
        delta = {'type': 'text_delta', 'text': block['text']}
    return [
        ('message_start', {'type': 'message_start', 'message': start}),
        ('content_block_start', {'type': 'content_block_start', 'index': 0, 'content_block': opening}),
        ('content_block_delta', {'type': 'content_block_delta', 'index': 0, 'delta': delta}),
        ('content_block_stop', {'type': 'content_block_stop', 'index': 0}),
        ('message_delta', {'type': 'message_delta',
                           'delta': {'stop_reason': stop, 'stop_sequence': None},
                           'usage': {'output_tokens': 2}}),
        ('message_stop', {'type': 'message_stop'}),
    ]


def openai_tool_call(reply: dict) -> dict:
    return {'id': reply.get('id', 'call_stub'), 'type': 'function',
            'function': {'name': reply['tool'], 'arguments': json.dumps(reply['input'])}}


def openai_completion(model: str, reply=REPLY) -> dict:
    if isinstance(reply, dict):
        message, finish = {'role': 'assistant', 'content': None, 'tool_calls': [openai_tool_call(reply)]}, 'tool_calls'
    else:
        message, finish = {'role': 'assistant', 'content': reply}, 'stop'
    return {
        'id': 'chatcmpl-stub', 'object': 'chat.completion', 'created': 0, 'model': model,
        'choices': [{'index': 0, 'message': message, 'finish_reason': finish}],
        'usage': {'prompt_tokens': 1, 'completion_tokens': 2, 'total_tokens': 3},
    }


def openai_chunks(model: str, reply=REPLY) -> list[dict]:
    base = {'id': 'chatcmpl-stub', 'object': 'chat.completion.chunk', 'created': 0, 'model': model}
    if isinstance(reply, dict):
        delta, finish = {'role': 'assistant', 'tool_calls': [{'index': 0, **openai_tool_call(reply)}]}, 'tool_calls'
    else:
        delta, finish = {'role': 'assistant', 'content': reply}, 'stop'
    return [
        {**base, 'choices': [{'index': 0, 'delta': delta, 'finish_reason': None}]},
        {**base, 'choices': [{'index': 0, 'delta': {}, 'finish_reason': finish}],
         'usage': {'prompt_tokens': 1, 'completion_tokens': 2, 'total_tokens': 3}},
    ]


class Tee:
    """A request stream that keeps a copy of every byte read from it, so the request can be saved
    exactly as it arrived: http.server reads the request line and headers through readline, and the
    body through read."""

    def __init__(self, stream):
        self.stream, self.seen = stream, bytearray()

    def readline(self, *args) -> bytes:
        data = self.stream.readline(*args)
        self.seen += data
        return data

    def read(self, *args) -> bytes:
        data = self.stream.read(*args)
        self.seen += data
        return data

    def __getattr__(self, name):
        return getattr(self.stream, name)


def make_handler(record_path: str, lock: threading.Lock, script: list, reply_for=None,
                 raw_dir: str | None = None):
    count = [0]   # requests recorded so far: the next raw file's number
    def next_reply(body):
        with lock:
            if reply_for:
                return reply_for(body) or REPLY
            return script.pop(0) if script else REPLY

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep test output quiet
            pass

        def setup(self):
            super().setup()
            if raw_dir:
                self.rfile = Tee(self.rfile)

        def handle_one_request(self):
            if raw_dir:   # a kept-alive connection carries several requests: one raw file each
                self.rfile.seen.clear()
            super().handle_one_request()

        def _record(self, body) -> None:
            with lock:
                with open(record_path, 'a') as f:
                    f.write(json.dumps({'path': self.path, 'body': body}) + '\n')
                if raw_dir:
                    (Path(raw_dir) / f'{count[0]:04d}.http').write_bytes(bytes(self.rfile.seen))
                count[0] += 1

        def _send_json(self, payload: dict, status: int = 200) -> None:
            data = json.dumps(payload).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _send_sse(self, frames: list[str]) -> None:
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Cache-Control', 'no-cache')
            self.send_header('Connection', 'close')
            self.end_headers()
            for frame in frames:
                self.wfile.write(frame.encode())
                self.wfile.flush()
            self.close_connection = True

        def do_GET(self):
            self._record(None)
            if self.path.rstrip('/').endswith('/models'):
                self._send_json({'object': 'list', 'data': [{'id': MODEL, 'object': 'model'}]})
            else:
                self._send_json({'error': 'not found'}, 404)

        def do_POST(self):
            length = int(self.headers.get('Content-Length') or 0)
            raw = self.rfile.read(length) if length else b''
            try:
                body = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                body = {'_raw': raw.decode(errors='replace')}
            self._record(body)

            path = self.path.split('?', 1)[0].rstrip('/')
            model = body.get('model', MODEL) if isinstance(body, dict) else MODEL
            stream = isinstance(body, dict) and body.get('stream')

            if path.endswith('/messages/count_tokens'):
                self._send_json({'input_tokens': 1})
            elif path.endswith('/messages'):
                reply = next_reply(body)
                if stream:
                    self._send_sse([f'event: {name}\ndata: {json.dumps(data)}\n\n'
                                    for name, data in anthropic_events(model, reply)])
                else:
                    self._send_json(anthropic_message(model, reply))
            elif path.endswith('/chat/completions'):
                reply = next_reply(body)
                if stream:
                    frames = [f'data: {json.dumps(c)}\n\n' for c in openai_chunks(model, reply)]
                    self._send_sse(frames + ['data: [DONE]\n\n'])
                else:
                    self._send_json(openai_completion(model, reply))
            else:
                self._send_json({'error': f'stub does not implement {self.path}'}, 404)

    return Handler


class StubModel:
    """Run the stub in a background thread: `with StubModel(path) as stub: stub.url`."""

    def __init__(self, record_path: str, port: int = 0, script: list | None = None, reply_for=None,
                 raw_dir: str | None = None):
        self.record_path, self.raw_dir = record_path, raw_dir
        if raw_dir:
            Path(raw_dir).mkdir(parents=True, exist_ok=True)
        handler = make_handler(record_path, threading.Lock(), list(script or []), reply_for, raw_dir)
        self.server = ThreadingHTTPServer(('127.0.0.1', port), handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        return f'http://127.0.0.1:{self.server.server_address[1]}'

    def __enter__(self) -> 'StubModel':
        self.thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self.server.shutdown()
        self.server.server_close()

    def raw(self, index: int) -> bytes:
        """The index-th request (the same as requests()[index]) exactly as it arrived."""
        if not self.raw_dir:
            raise ValueError('this stub was started without a raw directory')
        return (Path(self.raw_dir) / f'{index:04d}.http').read_bytes()

    def requests(self) -> list[dict]:
        try:
            with open(self.record_path) as f:
                return [json.loads(line) for line in f if line.strip()]
        except FileNotFoundError:
            return []


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--port', type=int, default=8765)
    parser.add_argument('--record', required=True, help='JSON-lines file to append requests to')
    parser.add_argument('--raw', help='directory to save each request in, exactly as it arrived')
    args = parser.parse_args()
    stub = StubModel(args.record, args.port, raw_dir=args.raw)
    print(f'stub model listening on {stub.url}, recording to {args.record}')
    try:
        stub.server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
