import asyncio
import logging
import re

import aioble
import bluetooth

from picow_home_lib import cfg_manager, cmd_processor, system

log = logging.getLogger(__name__)

# Standard Nordic UART Service (NUS) UUIDs
_UART_SERVICE_UUID = bluetooth.UUID("6E400001-B5A3-F393-E0A9-E50E24DCCA9E")
_UART_RX_CHAR_UUID = bluetooth.UUID("6E400002-B5A3-F393-E0A9-E50E24DCCA9E") # Central writes here
_UART_TX_CHAR_UUID = bluetooth.UUID("6E400003-B5A3-F393-E0A9-E50E24DCCA9E") # Peripheral notifies here

# Register GATT server
uart_service = aioble.Service(_UART_SERVICE_UUID)
rx_char = aioble.BufferedCharacteristic(uart_service,_UART_RX_CHAR_UUID,write=True,write_no_response=True,max_len=80)
tx_char = aioble.Characteristic(uart_service, _UART_TX_CHAR_UUID, read=True, notify=True)
aioble.register_services(uart_service)
aioble.config(mtu=80)

class BleLogHandler(logging.Handler):
    def __init__(self, writer):
        super().__init__()
        self._writer = writer

    def emit(self, record):
        msg = self.format(record)
        self._writer.write(msg)

# creates a stream-like write interface to the bluetooth connection
class tx_stream:
    def __init__(self, connection, tx_char, max_chunk=20, tx_threshold=256):
        self._conn = connection
        self._tx_char = tx_char
        self._max_chunk = max_chunk
        self._tx_threshold = tx_threshold

        self._tx_buf = bytearray()

        self._tx_ready = asyncio.Event()    # write -> tx_loop wakeup
        self._tx_drained = asyncio.Event()  # write/tx_loop flow control to drain
        self._tx_drained.set()

        self._tx_task = asyncio.create_task(self._tx_loop())

    async def _tx_loop(self):
        try:
            while self._conn.is_connected():
                if not self._tx_buf:
                    self._tx_ready.clear()
                    await self._tx_ready.wait()
                    continue

                chunk = bytes(self._tx_buf[: self._max_chunk])
                # del self._tx_buf[: self._max_chunk] - another MicroPython limitation
                self._tx_buf = self._tx_buf[self._max_chunk:]

                if len(self._tx_buf) <= self._tx_threshold:
                    self._tx_drained.set()

                self._tx_char.notify(self._conn, chunk)
                await asyncio.sleep_ms(5)   # Prevent notification queue overflow
        except Exception as e:
            log.error(f'_tx_loop() exception: {e}')

    def write(self, buf):
        if isinstance(buf, str):
            buf = buf.encode('utf-8')

        self._tx_buf.extend(buf)
        if self._tx_buf > self._tx_threshold:
            self._tx_drained.clear()
        self._tx_ready.set()

    async def drain(self):
        await self._tx_drained.wait()

async def client_handler(connection):
    """Handles incoming serial messages from the connected phone/PC."""

    await asyncio.sleep(1)      # this delay ensures that the prompt makes it out
    # register this process in the system task list
    task_id = asyncio.current_task()
    system.reg_task(task_id, 'bluetooth session')

    # set up a stream interface for writing to the ble console
    writer = tx_stream(connection, tx_char, max_chunk=50)

    history = ['']
    history_start = 1
    command = None
    while connection.is_connected():
        # update the command history
        if command:
            history.insert(-1, command)
            if len(history) > 30:
                history.pop(0)
                history_start += 1
        try:
            prompt = '*> ' if cfg_manager.config_modified else '> '
            writer.write(prompt)
            await writer.drain()

            # Wait for the central device to write to the RX characteristic
            await rx_char.written()
            command = rx_char.read().decode("utf-8").strip()

            # insert the command into the output
            writer.write(f'{command}\n')

            # no command?
            if command == '':
                continue

            # bang commands
            if command.startswith(('!', '^')):
                # repeat previous command
                if command.startswith('!!'):
                    command = history[-2]+command[2:]

                # asking for a specific command from history?
                elif result := re.match(r'!(\d+)$', command):
                    entry = int(result.group(1))
                    index = entry - history_start
                    if 0 <= index < len(history):
                        command = history[index]
                    else:
                        command = None

                # search for a previous command?
                elif result := re.match(r'!(\w+)$', command):
                    prefix = result.group(1)
                    for cmd in reversed(history):
                        if cmd.startswith(prefix):
                            command = cmd
                            break
                    else:
                        command = None

                # quick fix?
                elif result := re.match(r'\^(.+?)\^(.*)', command):
                    pattern, replacement = result.groups()
                    for cmd in reversed(history):
                        if (start := cmd.find(pattern)) != -1:
                            command = cmd[:start]+replacement+cmd[start+len(pattern):]
                            break
                    else:
                        command = None

                # did search fail?
                if command is None:
                    writer.write(b'command search failed\n')
                    continue

                # display the recalled command
                writer.write(f'{prompt}{command}\n')

            # are they asking for history?
            if command.startswith('hist'):
                for n,h in enumerate(history[:-1], history_start):
                    writer.write(f'{n} {h}\n')
                continue

            # exiting?
            if command.startswith('quit'):
                break

            # comnand interface help
            if command=='?':
                writer.write('BLE commands:\n')
                writer.write(' history          - view a numbered list of past commands\n')
                writer.write(' !!               - re-run the last command\n')
                writer.write(' !<prefix>        - re-run a previous command starting with <prefix>\n')
                writer.write(' !<number>        - re-run a specific command\n')
                continue

            # call cmd_processor
            response = await cmd_processor.process(command)
            writer.write(response)

        except asyncio.CancelledError:
            break
        except Exception as e:
            log.warning(f"BLE client_handler Error: {e}")
    
    if connection.is_connected():
        await connection.disconnect(timeout_ms=2000)

    system.del_task(task_id)

async def ble_console():
    """Advertises the BLE console and manages connections."""
    while True:
        log.debug("Advertising BLE UART Console...")
        async with await aioble.advertise(
            250_000, # 250ms interval
            name=cfg_manager.config.get('SYSTEM', 'hostname', fallback='home_lib_default'),
            services=[_UART_SERVICE_UUID],
        ) as connection:
            await connection.exchange_mtu(80)
            log.info(f"Connected to: {connection.device}")

            # run the client handler as a separate task protect this process from exceptions
            t_rx = asyncio.create_task(client_handler(connection))
            await connection.disconnected()
            t_rx.cancel()

            log.info("Disconnected.")

if __name__ == '__main__':
    cfg_manager.read_config('config.ini')
    asyncio.run(ble_console())
