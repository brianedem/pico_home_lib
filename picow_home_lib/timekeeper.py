# Synchronize the RTC to UTC time
# - background routine periodically synchronizes RTC to UTC time using NTP

import asyncio
import logging
import select
import socket
import struct
import time

import machine

from picow_home_lib import cfg_manager, cmd_processor
from picow_home_lib import system
from picow_home_lib.wlan import network_up

log = logging.getLogger(__name__)

ntp_org_host = "pool.ntp.org"
google_host = "time.google.com"

NTP_DELTA = 3155673600 if time.gmtime(0)[0] == 2000 else 2208988800
def ntp_time(ntp_host):
    NTP_QUERY = bytearray(48)
    NTP_QUERY[0] = 0x1B
    try:
        addr = socket.getaddrinfo(ntp_host, 123)[0][-1]
    except OSError:
        # OSError: -2 when network is down
        #  this is also the error when requesting an unresolvable host name
        log.warning('NTP_QUERY failed to get NTP host address')
        return 0
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    poller = select.poll()
    poller.register(s, select.POLLIN)
    try:
        s.sendto(NTP_QUERY, addr)
        if poller.poll(1000):
            msg = s.recv(48)
            val = struct.unpack("!I", msg[40:44])[0]
            return max(val - NTP_DELTA, 0)
    except OSError:
        # OSError: [Errno 113] EHOSTUNREACH when network is down
        log.warning('NTP_QUERY failed')
    finally:
        s.close()
    return 0

async def timezone_monitor():
    config = cfg_manager.config
    previous_tz = None
    while True:
        version = cfg_manager.config_version
        if 'SYSTEM' in config:
            tz = config.get('SYSTEM', 'TZ', fallback='')
            if tz != previous_tz:   # did the timezone change?
                previous_tz = tz
                print(f'setting timezone: {tz}')
                time.tzset(tz)

        print('awaiting config change')
        await cfg_manager.notify_on_change(version)
        print('config changed')

last_timesync = None
async def timesyncd():
    # start up the task that sets and monitors the timezone setting
    system.tasks[asyncio.create_task(timezone_monitor())] = 'timezone_monitor'

    # wait for the network to come up before trying to set time
    await network_up.wait()
    ntp_host = ntp_org_host
    while True:
        t = ntp_time(ntp_host)
        if t != 0:
            tm = time.gmtime(t)
            machine.RTC().datetime((tm[0], tm[1], tm[2], tm[6] + 1, tm[3], tm[4], tm[5], 0))
            last_timesync = time.strftime('%a, %d %b %Y %H:%M:%S', time.localtime())
            log.info('timesync at ' + last_timesync)
            await asyncio.sleep(24*3600)    # update once a day
        else:
            log.info('timesync failed at ' + time.strftime('%a, %d %b %Y %H:%M:%S', time.localtime()))
            await network_up.wait()

def status(*args):
    t = time.localtime()
    ft = time.strftime('%a, %d %b %Y %H:%M:%S', t)
    return f'{ft} {time.tzname[t.tm_isdst]}, last timesync at {last_timesync}\n'

def zones(*args):
    response = 'Known timezones:\n'
    for fp in time.timezones:
        response += f'{fp}\n'
    return response

cmd_list = (
    (r'time status', status,
        'time status                report current time, last network time synchronization'),
    (r'time zones', zones,
        'time zones                 list timezones known to system'),
)
cmd_processor.reg_cmds(None, cmd_list)

if __name__ == '__main__':
    '''
    # set up the linux/darwin system to mimic an embedded micropython system
    import os
    os.environ['TZ'] = 'UTC'
    time.tzset()
'''
    t = time.localtime()
    print(t, time.tzname)
#   time.tzset(PT)

    t = time.localtime()
    print(t, time.tzname)
    print(tuple(t), time.tzname)

    ft = time.time() + 180*24*3600
    t = time.localtime(ft)
    print(t, time.tzname[t.tm_isdst])
    t = time.localtime(ft)
    print(t, time.tzname[t.tm_isdst])

    t = ntp_time(ntp_org_host)
    print (t)
    print(time.localtime(t))
