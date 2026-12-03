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

def config_logging():
    # set up root logger
    root = logging.getLogger()
    root.setLevel(logging.DEBUG)

    # set up console logger
    console_fmt = logging.Formatter('%(levelname)s:%(name)s:%(message)s')
    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.INFO)
    console_handler.setFormatter(console_fmt)

    root.addHandler(console_handler)

    # set up a logger to a memory buffer
    mem_fmt = logging.Formatter('%(asctime)s %(levelname)-8s:%(name)s:%(message)s')
    mem_handler = MemoryLogHandler()
    mem_handler.setLevel(logging.DEBUG)
    mem_handler.setFormatter(mem_fmt)

    root.addHandler(mem_handler)

def get_logs():
    return '\n'.join(_memory_buffer) + '\n'

cmd_list = (
    (r'log show', get_logs,
        'log show                       display logs'),
)
