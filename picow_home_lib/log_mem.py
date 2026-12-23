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

    # set up a logger to a memory buffer
    mem_fmt = logging.Formatter('%(asctime)s %(levelname)-8s:%(name)s:%(message)s')
    mem_handler = MemoryLogHandler()
    mem_handler.setLevel(logging.DEBUG)
    mem_handler.setFormatter(mem_fmt)

    root = logging.getLogger()
    root.addHandler(mem_handler)

def get_logs():
    return '\n'.join(_memory_buffer) + '\n'

cmd_list = (
    (r'show +log', get_logs,
        'show log                       display logs'),
)
