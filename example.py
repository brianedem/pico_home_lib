import asyncio

import machine
from picow_home_lib import system, web_server

sensor = machine.ADC(machine.ADC.CORE_TEMP)
conversion_factor = 3.3/65535

def temperature(*args):
    voltage = sensor.read_u16() * conversion_factor
    temp_c = 27 - (voltage - 0.706) / 0.001721
    response = 'HTTP/1.0 200 OK\r\nContent-type: text/html\r\n\r\n'
    response += f'temperature = {temp_c:.1f}C'
    return response

web_server.add_api('temperature', temperature)

asyncio.run(system.system())
