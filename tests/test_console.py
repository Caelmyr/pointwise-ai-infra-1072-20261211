from contextlib import redirect_stdout
from http.client import HTTPConnection
from io import BytesIO, StringIO
import json
from threading import Thread
import unittest
from unittest.mock import patch

from rotorcue.__main__ import main
from rotorcue.console import bench, demo, fuzz, listener
from rotorcue.console.http import BadInput, dispatch, read_json
from tests.sample import model, temporary_desk


class TestConsole(unittest.TestCase):
    def setUp(self):
        self.desk, self.path = temporary_desk(self)

    def test_station_demo_runs_one_workday_loop(self):
        summary = demo(self.desk)
        self.assertEqual(summary['qualification']['state'], 'qualified')
        self.assertEqual([row['score'] for row in summary['clip']], ['4', '12'])
        self.assertEqual(summary['journal']['last_sequence'], 4)
        self.assertEqual(self.desk.act('status', {})['active'], 'bearing-demo')

    def test_bench_reports_nonempty_tail_and_measured_time(self):
        result = bench(self.desk, 99, 2)
        self.assertEqual(result['files'], 2)
        self.assertEqual(result['capture_count'], 99)
        self.assertGreater(result['peak_bytes'], 0)
        self.assertGreater(result['latency_p95_ms'], 0)
        self.assertGreater(result['throughput_captures_per_second'], 0)

    def test_fuzzer_is_seeded_and_rejects_altered_retransmissions(self):
        result = fuzz(self.desk, 4, 7)
        self.assertEqual(result, {'seed': 7, 'verified_transports': 4, 'rejected_conflicts': 4})
        self.assertEqual(fuzz(self.desk, 4, 7), result)

    def test_stdin_entry_opens_same_register_and_routes(self):
        payload = StringIO(json.dumps(model(gain='2/4')))
        reply = StringIO()
        with patch('sys.stdin', payload), redirect_stdout(reply):
            main(['--db', str(self.path), 'install'])
        installed = json.loads(reply.getvalue())
        self.assertEqual(installed['gain'], '1/2')
        self.assertEqual(self.desk.act('status', {})['heads']['home'], installed)

    def test_route_metadata_and_validation(self):
        status, gets = dispatch(self.desk, 'GET', '/routes', lambda: None)
        self.assertEqual(status, 200)
        self.assertIn('/api/begin', gets['POST'])
        self.assertIn('/api/qualify', gets['POST'])
        self.assertEqual(dispatch(self.desk, 'GET', '/api/begin', lambda: {})[0], 405)
        self.assertEqual(dispatch(self.desk, 'POST', '/api/unused', lambda: {})[0], 404)
        self.assertEqual(dispatch(self.desk, 'POST', '/api/begin', lambda: [])[0], 422)

    def test_body_reader_rejects_incomplete_or_non_utf8_body(self):
        heads = {'Content-Type': 'application/json', 'Content-Length': '2'}
        self.assertEqual(read_json(heads, BytesIO(b'{}')), {})
        for changes, data, code in [({}, b'{', 400), ({}, b'\xff\x01', 400),
                                    ({'Content-Length': '2100000'}, b'', 413),
                                    ({'Content-Type': 'text/plain'}, b'{}', 415),
                                    ({'Content-Length': '-4'}, b'{}', 411)]:
            with self.subTest(changes=changes, data=data), self.assertRaises(BadInput) as error:
                read_json(dict(heads, **changes), BytesIO(data))
            self.assertEqual(error.exception.status, code)

    def test_actual_http_listener_installs_and_scores(self):
        with listener('127.0.0.1', 0, self.desk) as server:
            worker = Thread(target=server.serve_forever, kwargs={'poll_interval': .01})
            worker.start()
            connection = HTTPConnection('127.0.0.1', server.server_port, timeout=2)
            try:
                def call(method, path, body=None):
                    connection.request(method, path, json.dumps(body) if body is not None else None,
                                       {'Content-Type': 'application/json'})
                    response = connection.getresponse()
                    return response.status, json.loads(response.read())

                self.assertEqual(call('GET', '/healthz')[1]['state'], 'ready')
                self.assertEqual(call('POST', '/api/install', model())[0], 200)
                self.assertEqual(call('POST', '/api/activate', {'head': 'home'}), (200, {'active': 'home'}))
                self.assertEqual(call('POST', '/api/short', {'sample': 4})[1]['score'], '2')
            finally:
                connection.close()
                server.shutdown()
                worker.join(timeout=2)
