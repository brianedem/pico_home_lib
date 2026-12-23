import asyncio
import json
import logging

logging.basicConfig(level=logging.INFO)

import machine
from picow_home_lib import system, web_server


# An async task that runs in background polling the temperature
sensor = machine.ADC(machine.ADC.CORE_TEMP)
conversion_factor = 3.3/65535

temp_c = None
max_temp = None
min_temp = None

async def update_temperature():
    global temp_c, max_temp, min_temp
    while True:
        voltage = sensor.read_u16() * conversion_factor
        temp_c = 27 - (voltage - 0.706) / 0.001721
        if not max_temp or temp_c > max_temp:
            max_temp = temp_c
        if not min_temp or temp_c < min_temp:
            min_temp = temp_c
        await asyncio.sleep(10)

system.add_user_task(update_temperature())

# API functions
def temperature(environ, body):

#   if 'application/json'in environ['accept']:
    if True:
        response = 'HTTP/1.0 200 OK\r\nContent-type: application/json\r\n\r\n'
        data = {'temperature': temp_c, 'min_temp': min_temp, 'max_temp': max_temp}
        response += json.dumps(data)
        return response

    else:
        return 406

web_server.add_api('temperature', temperature)

asyncio.run(system.system())
