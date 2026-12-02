import logging

from picow_home_lib import cmd_processor

_memory_buffer = []

class MemoryLogHandler(logging.Handler):
    def __init__(self, size=100):
        super().__init__()
        self.buffer_size = size

        cmd_processor.reg_cmds(None, cmd_list)

    def emit(self, record):
        msg = self.format(record)
        _memory_buffer.append(msg)
        if len(_memory_buffer) > self.buffer_size:
            _memory_buffer.pop(0)

def get_logs():
    return '\n'.join(_memory_buffer) + '\n'

cmd_list = (
    (r'log show', get_logs,
        'log show                       display logs'),
)
