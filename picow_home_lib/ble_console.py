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

async def rx_task(connection):
    """Handles incoming serial messages from the connected phone/PC."""

    # register this process in the system task list
    task_id = asyncio.current_task()
    context = system.reg_task(task_id, 'bluetooth session')

    history = ['']
    history_start = 1
    command = None
    await asyncio.sleep(1)      # this delay ensures that the prompt makes it out
    while connection.is_connected():
        if command:
            history.insert(-1, command)
            if len(history) > 30:
                history.pop(0)
                history_start += 1
        try:
            prompt = '*> ' if cfg_manager.config_modified else '> '
            tx_char.notify(connection, prompt)

            # Wait for the central device to write to the RX characteristic
            await rx_char.written()
            command = rx_char.read().decode("utf-8").strip()

            # insert the command into the output
            tx_char.notify(connection, f'{command}\n')

            # no command?
            if command == '':
                continue

            # bang commands
            if command.startswith('!'):
                # repeat previous command
                if command.startswith('!!'):
                    command = history[-2]+command[2:]

                # search for a previous command?
                elif command.startswith('!?'):
                    event = command[2:]
                    for cmd in reversed(history):
                        if event in cmd:
                            command = cmd
                            break
                    else:
                        # search failed
                        tx_char.notify(connection, f'no such event: {event}\n')
                        command = None
                        continue

                # asking for a specific command from history?
                elif result := re.match(r'!(\d+)', command):
                    try:
                        # MicroPython does not support re.fullmatch
                        if result.end() != len(command):
                            assert ValueError
                        entry = int(result.group(1))
                        if not history_start <= entry < history_start+len(history[:-1]):
                            assert ValueError
                        command = history[entry-history_start]
                    except ValueError:
                        tx_char.notify(connection, f'no such event: {command[1:]}\n')
                        command = None
                        continue
                else:
                    tx_char.notify(connection, f'event not found: {command[1:]}\n')
                    command = None
                    continue

                # display the recalled command
                tx_char.notify(connection, command+'\n')

            # are they asking for history?
            if command.startswith('hist'):
                for n,h in enumerate(history[:-1], history_start):
                    tx_char.notify(connection, f'{n} {h}\n')
                continue

            # call cmd_processor
            response = await cmd_processor.process(command)

            # BLE has a message size limitation - send a chunk at a time
            while response:
                if len(response) > 50:
                    buffer = response[:50]
                    response = response[50:]
                else:
                    buffer = response
                    response = ''
                tx_char.notify(connection, buffer.encode('utf-8'))

        except asyncio.CancelledError:
            break
        except Exception as e:
            log.warning(f"RX Error: {e}")
    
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

            t_rx = asyncio.create_task(rx_task(connection))
            await connection.disconnected()
            t_rx.cancel()

            log.info("Disconnected.")

if __name__ == '__main__':
    cfg_manager.read_config('config.ini')
    asyncio.run(ble_console())
