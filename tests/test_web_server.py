import importlib.util
from functools import partial
from http import HTTPStatus
from http.client import HTTPConnection
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch


spec = importlib.util.spec_from_file_location(
    'apertium_regtest', Path(__file__).resolve().parents[1] / 'apertium-regtest.py'
)
regtest = importlib.util.module_from_spec(spec)
spec.loader.exec_module(regtest)


class WebServerTests(unittest.TestCase):
    def test_client_disconnect_while_writing_error_closes_connection(self):
        for disconnected in (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            with self.subTest(disconnected=disconnected):
                handler = object.__new__(regtest.CallbackRequestHandler)
                handler.close_connection = False
                with patch.object(regtest.http.server.SimpleHTTPRequestHandler, 'send_error',
                                  side_effect=disconnected):
                    handler.send_error(HTTPStatus.NOT_FOUND, 'File not found')
                self.assertTrue(handler.close_connection)

    def test_unrelated_socket_error_is_not_suppressed(self):
        handler = object.__new__(regtest.CallbackRequestHandler)
        with patch.object(regtest.http.server.SimpleHTTPRequestHandler, 'send_error',
                          side_effect=OSError('unexpected failure')):
            with self.assertRaisesRegex(OSError, 'unexpected failure'):
                handler.send_error(HTTPStatus.NOT_FOUND, 'File not found')

    def test_missing_favicon_returns_404_and_server_serves_the_next_request(self):
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, 'index.html').write_text('Regtest fixture', encoding='utf-8')
            handle = partial(regtest.CallbackRequestHandler, directory=directory)
            with regtest.BigQueueServer(('127.0.0.1', 0), handle) as server:
                worker = threading.Thread(target=server.serve_forever, daemon=True)
                worker.start()
                try:
                    connection = HTTPConnection(*server.server_address, timeout=5)
                    try:
                        connection.request('GET', '/favicon.ico')
                        response = connection.getresponse()
                        self.assertEqual(response.status, HTTPStatus.NOT_FOUND)
                        response.read()

                        connection.request('GET', '/')
                        response = connection.getresponse()
                        self.assertEqual(response.status, HTTPStatus.OK)
                        self.assertEqual(response.read(), b'Regtest fixture')
                    finally:
                        connection.close()
                finally:
                    server.shutdown()
                    worker.join()
