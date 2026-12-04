#import re
#import sys

import asyncio
import logging
#import platform

from picow_home_lib import (
    async_telnet,
    ble_console,
    cfg_manager,
    led,
    log_mem,
    usb_console,
    wlan,
)
#import time
#import timekeeper as tk

log = logging.getLogger(__name__)

config_file = 'config.ini'

tasks = {}

def except_handler(loop, context):
    ex = context['exception']
    fut = context['future']
    if fut in tasks:
        log.error(f'task exception: {tasks[fut]} threw: {ex}')
    else:
        log.error(f'task exception: "unknown task" threw: {ex}')

async def system():
    log_mem.config_logging()

    loop = asyncio.get_event_loop()
    loop.set_exception_handler(except_handler)

    # read the configuration file
    cfg_manager.read_config(config_file)

    try:
        # start the LED blinking
        led.set_mode(led.Mode.BLINK, 1.0)

        # set up USB console
        tasks[asyncio.create_task(usb_console.console_task())] = 'usb_console'

        # apply configuration options to logging
        # TODO - network logging

        # start up the WIFI management
        tasks[asyncio.create_task(wlan.wifi_manager())] = 'wifi_manager'

        # set timezone

        # set up bluetooth
        tasks[asyncio.create_task(ble_console.ble_console())] = 'ble_console'

        # set up telnet
        tasks[asyncio.create_task(async_telnet.telnet_manager())] = 'telnet_manager'

        ## Classes

        # ntfy

        while True:
            await asyncio.sleep(1)
        print('all tasks completed')

    except asyncio.CancelledError:
        print('system() cancelled')
    except Exception as e:
        print(f'system() got: {e}')
