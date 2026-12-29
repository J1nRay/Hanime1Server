import errno
import socket
from unittest.mock import Mock, patch

import pytest

import embedded


def test_android_upgrade_retries_busy_port_only():
    address = ("127.0.0.1", 17802)
    busy = OSError(errno.EADDRINUSE, "busy")
    sock = Mock()
    sock.bind.side_effect = [busy, None]
    with patch.object(embedded, "time") as clock:
        clock.monotonic.side_effect = [0, 1]
        embedded._bind(sock, address, True)
        clock.sleep.assert_called_once_with(1)
    sock.setsockopt.assert_called_once_with(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    assert sock.bind.call_count == 2
    sock.bind.assert_called_with(address)

    sock.bind.side_effect = busy
    with patch.object(embedded, "time") as clock, pytest.raises(OSError):
        clock.monotonic.side_effect = [0, 65]
        embedded._bind(sock, address, True)
    clock.sleep.assert_not_called()
    sock = Mock()
    sock.bind.side_effect = busy
    with pytest.raises(OSError):
        embedded._bind(sock, address, False)
    sock.setsockopt.assert_not_called()
    sock.bind.assert_called_once_with(address)
