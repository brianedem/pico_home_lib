import asyncio
import time

import logger

from picow_home_lib import cfg_manager, configparser, wlan

log = logger.getLogger(__name__)

config = cfg_manager.config

last_warning = ''

async def ntfy(message):
    global last_warning

    # make sure that we have a NTFY server and topic
    try:
        ntfy_server = config.get('NTFY', 'server')
        ntfy_topic = config.get('NTFY', 'topic')
        warning = ''
    except KeyError:
        warning = 'NTFY section missing from configuration file'
    except configparser.NoOptionError as e:
        warning = f'{e} of configuration file'

    if warning:
        if warning != last_warning:
            log.warning(warning)
            last_warning = warning
        return

    # make sure that the network is up
    if not wlan.network_op:
        return

    # format the message
    timestamp = time.strftime("%a, %d %b %Y %H:%M", time.localtime())
    message = f'{message} {timestamp}'
    req = '\r\n'.join((
        f'POST /{ntfy_topic} HTTP/1.1',
         'Host: ntfy.sh',
        f'Content-Length: {len(message)}',
         '',
        message))

    log.debug('Sending {message} to {server}')
    (reader, writer) = await asyncio.open_connection(ntfy_server, 80)
    writer.write(req.encode())

    await writer.drain()
    resp = await reader.readline()
    if '200 OK' in resp.decode():
        log.debug('received OK response from ntfy server')
    else:
        log.warning(f'ntfy server response: {resp}')
    writer.close()
    await writer.wait_closed()

