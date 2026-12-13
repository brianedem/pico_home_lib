#import re
#import sys

import asyncio
import gc
import logging
#import platform

from picow_home_lib import (
    async_telnet,
    ble_console,
    cfg_manager,
    cmd_processor,
    led,
    log_mem,
    timekeeper,
    usb_console,
    wlan,
)

# set up root logger
root = logging.getLogger()
root.setLevel(logging.DEBUG)

# set up console handler - MicroPython has populated this
#console_fmt = logging.Formatter('%(levelname)s:%(name)s:%(message)s')
#console_handler = logging.StreamHandler()
#console_handler.setLevel(logging.INFO)
#console_handler.setFormatter(console_fmt)
#root.addHandler(console_handler)

# set up module logger
log = logging.getLogger(__name__)

config_file = 'config.ini'

tasks = {}
def reg_task(task, name):
    global tasks
    tasks[task] = {'name': name}

def except_handler(loop, context):
    ex = context['exception']
    fut = context['future']
    if fut in tasks:
        task_info = tasks[fut]
        name = task_info['name']
        log.error(f'task exception: {name} threw: {ex}')
        task_info['exception'] = f'{ex}'
    else:
        log.error(f'task exception: "unknown task" threw: {ex}')

async def system():
    log_mem.config_logging(root)
    cmd_processor.reg_cmds(None, cmd_list)

    loop = asyncio.get_event_loop()
    loop.set_exception_handler(except_handler)

    # read the configuration file
    cfg_manager.read_config(config_file)

    try:
        # start the LED blinking
        led.set_mode(led.Mode.BLINK, 1.0)

        # start USB console
        reg_task(asyncio.create_task(usb_console.console_task()), 'usb console')

        # start bluetooth
        reg_task(asyncio.create_task(ble_console.ble_console()), 'ble console')

        # start WIFI management
        reg_task(asyncio.create_task(wlan.wifi_manager()), 'wifi manager')

        # start time synchronization
        reg_task(asyncio.create_task(timekeeper.timesyncd()), 'time sync')

        # set up telnet
        reg_task(asyncio.create_task(async_telnet.telnet_manager()), 'telnet manager')

        # apply configuration options to logging
        # TODO - network logging

        ## TODO
        # Messaging
        #  mqtt
        #  ntfy
        # async Serial IO
        # async modbus access
        # logging to a network log server
        ##
        # Map out remaining modules needed for:
        #  PeaceFair power monitors
        #  Doorbell current monitor
        #   background measurements
        #  Mailbox IO monitor
        ##
        # Determine how applications using this library hook in their tasks

        while True:
            await asyncio.sleep(1)
        print('all tasks completed')

    except asyncio.CancelledError:
        print('system() cancelled')
    except Exception as e:
        print(f'system() got: {e}')

def _status():
    result      =  ' Tasks               State     Info\n'
    try:
        for p,info in tasks.items():
            state = 'done' if p.done() else 'running'
            name = info['name']
            exception = info.get('exception', '')
            result += f'{name:20}{state:8}  {exception}\n'
        result +=  '           Allocated    Free\n'
        result += f' Memory    {gc.mem_alloc():8}{gc.mem_free():10}\n'
        return result
    except:
        return result

cmd_list = (
    (r'system status', _status, 'system status'),
)
