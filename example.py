#import sys

import asyncio
import logging

from picow_home_lib import system, led, log_mem

#sys.path.append('picow_home_lib')
tests = 'LED LOGGING'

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
mem_handler = log_mem.MemoryLogHandler()
mem_handler.setLevel(logging.DEBUG)
mem_handler.setFormatter(mem_fmt)

root.addHandler(mem_handler)

# testing for logging
log = logging.getLogger(__name__)

if 'LOGGING' in tests:
    log.debug('debug')
    log.info('logging setup complete')
    log.warning('warning')
    log.error('test error level')
    log.critical('critical')

# testing for LED
if 'LED' not in tests:
    led.disable()

asyncio.run(system.system())
