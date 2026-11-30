import asyncio
import sys

from picow_home_lib import line_processor


async def console_task():
    # create awaitable sockets - this form only works in MicroPython
    reader = asyncio.StreamReader(sys.stdin)
    writer = asyncio.StreamWriter(sys.stdout)

    # mechanism to provide console echo and command line editing
    await line_processor.process(reader, writer)
