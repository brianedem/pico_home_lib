import asyncio
import struct

import logger

from picow_home_lib import cfg_manager, configparser, wlan

log = logger.getLogger(__name__)

# Code written by Google AI using the following prompt:
# Write a simple mqtt publisher in python not using the paho-mqtt library with asyncio compatability and an option for retain
def encode_string(text: str) -> bytes:
    """Encodes a UTF-8 string with a 2-byte big-endian length prefix."""
    encoded = text.encode('utf-8')
    return struct.pack('!H', len(encoded)) + encoded


def encode_remaining_length(length: int) -> bytes:
    """Encodes the remaining packet length using MQTT's variable-byte scheme."""
    encoded = bytearray()
    while True:
        digit = length % 128
        length //= 128
        if length > 0:
            digit |= 0x80
        encoded.append(digit)
        if length == 0:
            break
    return bytes(encoded)

# Exceptions:
#  ConnectionError: - raised if the broker rejects the connection
#  TimeoutError - raised if the connection to the broker times out
async def publish(
    topic: str, 
    payload: str = None, 
    retain: bool = False,
    broker: str = 'localhost', 
    port: int = 1883, 
    client_id: str = ""
):
    # 1. Build CONNECT packet (MQTT 3.1.1, Clean Session)
    var_header = encode_string("MQTT") + b'\x04\x02\x00\x3c'
    payload = encode_string(client_id)
    connect_packet = b'\x10' + encode_remaining_length(len(var_header) + len(payload)) + var_header + payload

    # 2. Build PUBLISH packet (QoS 0, Retain = 0)
    publish_header = bytes([0x30 | (0x01 if retain else 0x00)])
    pub_var_header = encode_string(topic)
    pub_payload = message.encode('utf-8')
    publish_packet = publish_header + encode_remaining_length(len(pub_var_header) + len(pub_payload)) + pub_var_header + pub_payload

    # 3. Build DISCONNECT packet
    disconnect_packet = b'\xe0\x00'

    # Open async TCP stream with a connection timeout
    reader, writer = await asyncio.wait_for(
        asyncio.open_connection(broker, port), 
        timeout=5.0
    )

    try:
        writer.write(connect_packet)
        await writer.drain()

        # Read exact 4-byte CONNACK response
        connack = await asyncio.wait_for(reader.readexactly(4), timeout=5.0)
        if connack[0] != 0x20 or connack[3] != 0x00:
            raise ConnectionError(f"Broker rejected connection. CONNACK: {connack.hex()}")

        writer.write(publish_packet)
        writer.write(disconnect_packet)
        await writer.drain()
    finally:
        writer.close()
        await writer.wait_closed()

# End code written by Google AI

config = cfg_manager.config

last_warning = ''

def send(payload, retain=False):
    global last_warning
    warning = ''

    # make sure that we have a NTFY server and topic
    try:
        mqtt_broker = config.get('MQTT', 'broker')
        mqtt_topic = config.get('MQTT', 'topic')
        client_id = config.get('SYSTEM', 'hostname')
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

    # message is a json object, so no additional formating is needed
    try:
        publish(mqtt_topic, payload, retain, mqtt_broker, client_id=client_id)

    except Exception as e:
        warning = f'{e}'
        if warning != last_warning:
            log.warning(warning)
            last_warning = warning
