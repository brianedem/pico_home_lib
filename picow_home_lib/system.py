#import re
#import sys

import asyncio
import gc
import io
import logging
import sys

from picow_home_lib import (
    async_telnet,
    ble_console,
    cfg_manager,
    cmd_processor,
    led,
    log_mem,
    timekeeper,
    usb_console,
    web_server,
    wlan,
)

# set up root logger
root = logging.getLogger()

# set up console handler - MicroPython has populated this
#console_fmt = logging.Formatter('%(levelname)s:%(name)s:%(message)s')
#console_handler = logging.StreamHandler()
#console_handler.setLevel(logging.INFO)
#console_handler.setFormatter(console_fmt)
#root.addHandler(console_handler)

# set up module logger
log = logging.getLogger(__name__)

config_file = 'config.ini'

# psudo process information tracking
tasks = {}
def reg_task(task, name):
    context = {'name': name}
    tasks[task] = context
    return context

def del_task(task):
    del tasks[task]

def except_handler(loop, context):
    buf = io.StringIO()
    exc = context.get('exception')
    if exc:
        fut = context.get('future')
        if fut in tasks:
            task_info = tasks[fut]
            name = task_info['name']
        else:
            name = 'unknown'

        print(f'Task {name} threw an exception', file=buf)
        sys.print_exception(exc, buf)
    else:
        print('Asyncio error:', context.get('message'), file=buf)

    log.error(buf.getvalue())

# mechanism to add user-supplied tasks
user_tasks = []
def add_user_task(task):
    user_tasks.append(task)

# start up all of the system tasks
async def system():
    log_mem.config_logging()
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

        # start the web server
        await asyncio.create_task(web_server.start_server())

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
        # start user tasks
        for task in user_tasks:
            _,task_name,_ = str(task).split("'")
            reg_task(asyncio.create_task(task), task_name)

        while True:
            await asyncio.sleep(1)
        print('all tasks completed')

    except asyncio.CancelledError:
        print('system() cancelled')
    except Exception as e:
        print(f'system() got: {e}')

def _status():
    result      =      ' Tasks               State     Info\n'
    try:
        for p,info in tasks.items():
            if hasattr(p, 'done'):
                state = 'done' if p.done() else 'active'
            else:
                state = 'unknown'
            name = info['name']
            exception = info.get('exception', '')
            result += f'{           name:20}{state:9} {exception}\n'

        a= gc.mem_alloc()
        f= gc.mem_free()
        result +=  '           Allocated    Free\n'
        result += f' Memory  {    a:10}  {   f:10}\n'
        return result
    except Exception as e:
        result += f'system._status() got: {e}\n'
        return result

cmd_list = (
    (r'show +system', _status,
        'show system                    show the system status'),
)
