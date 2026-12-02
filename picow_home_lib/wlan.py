import asyncio
import logging

import network  # type:ignore

from picow_home_lib import cfg_manager, cmd_processor, configparser

log = logging.getLogger(__name__)

wlan = None
ssid = None
ip = None

# The assertion of these events correspond to a change in the network state
# Each event is cleared at some point before the other is set
network_up = asyncio.Event()
network_down = asyncio.Event()

async def wifi_manager():
    global wlan, ssid, ip
    cmd_processor.reg_cmds(None, cmd_list)
    log.debug('setting hostname')
    network.hostname(cfg_manager.config.get('SYSTEM', 'hostname', fallback='home_lib_default'))

    log.debug('getting network.WLAN')
    wlan = network.WLAN(network.STA_IF)
    wlan.active(True)
    ssid = None

    while True:
        # if interface is connecting or up we need to disconnect first
        log.debug('checking config for known aps')
        while wlan.status() > network.STAT_IDLE:
            log.info('wlan startup - interface is busy - disconnecting')
            wlan.disconnect()
            await asyncio.sleep(1)
            if wlan.status() > network.STAT_IDLE:
                log.info('wlan startup - interface still busy - disconnecting')
                wlan.connect('','')
                await asyncio.sleep(1)

        # find an access point that have a password for
        log.debug('searching for known APs')
        while True:

            # from the configuration get the list of APs that we have passwords for
            version = cfg_manager.config_version
            try:
                known_access_points = cfg_manager.config.options('WIFI')
            except configparser.NoSectionError:
                known_access_points = []

            # if the list is empty wait for configuration update and try again
            if len(known_access_points) == 0:
                await cfg_manager.notify_on_change(version)
                continue

            # scan the available access points and see if there are any that
            # we know the password for
            log.debug('scanning available access points')
            for ssid in scan_ap(info=False):
                if ssid in known_access_points:
                    break
            else:
                log.debug('no suitable AP found')
                await asyncio.sleep(10)
                continue

            password = cfg_manager.config['WIFI'][ssid]
            break

        # connect to the selected AP
        log.info(f'Connecting to {ssid}')
        wlan.connect(ssid, password)
        network_down.clear()

        # monitor wifi connection status
        NOT_CONNECTED = 0
        CONNECTING = 1
        CONNECTED = 2
        cs = NOT_CONNECTED
        while True:
            status = wlan.status()
            if   cs is NOT_CONNECTED:
                if status == network.STAT_GOT_IP:
                    ip,_ = wlan.ipconfig('addr4')
                    network_up.set()
                    log.info('Network up')
                    cs = CONNECTED
                elif status < network.STAT_IDLE:
                    log.info(f'Connection attempt to {ssid} failed')
                    break
                else:
                    log.debug('wifi connecting')
                    cs = CONNECTING
            elif cs is CONNECTING:
                if status == network.STAT_GOT_IP:
                    ip,_ = wlan.ipconfig('addr4')
                    network_up.set()
                    log.info('Network up')
                    cs = CONNECTED
                elif status < network.STAT_IDLE:
                    log.info(f'Connection attempt to {ssid} failed')
                    cs = NOT_CONNECTED
                    break
            elif cs is CONNECTED:
                if status < network.STAT_IDLE:
                    network_up.clear()
                    log.info('Connection to {ssid} lost')
                    log.info('Network down')
                    cs = NOT_CONNECTED
                    break
                elif status < network.STAT_GOT_IP:
                    network_up.clear()
                    log.info(f'Reconnecting to {ssid}')
                    cs = CONNECTING
            await asyncio.sleep(1)

        # mark network down
        network_down.set()


# generate a list of APs sorted by rssi
def scan_ap(info=True, *args):
    ap_list = wlan.scan() # TODO the will block for seconds, so we need to perform in a sepatate thread
    # eliminate unnamed APs and weaker duplicates
    ap_rssi = {}
    for ap in ap_list:
        ssid = ap[0].decode()
        rssi = ap[3]
        if ssid in ap_rssi:
            ap_rssi[ssid] = max(ap_rssi[ssid], rssi)
        elif ssid != '':
            ap_rssi[ssid] = rssi

    # sort by AP signal strength and find the strongest AP in our list
    ap_sorted = sorted(ap_rssi, key=ap_rssi.get, reverse=True)
    if info:
        result = []
        for ap in ap_sorted:
            result.append(f'{ap_rssi[ap]:4} {ap}')
        return '\n'.join(result)
    else:
        return ap_sorted

def status(*args):
    if ssid is None:
        return 'use "config set WIFI <ssid> <password>" to set up WIFI'
    status = wlan.status()
    if status == network.STAT_IDLE:
        return 'no wifi connection attempt has been made'
    if status == network.STAT_WRONG_PASSWORD:
        return f'password for {ssid} incorrect'
    if status == network.STAT_NO_AP_FOUND:
        return 'AP is no longer responding'
    if status == network.STAT_CONNECT_FAIL:
        return f'connection to {ssid} failed'
    if network.STAT_IDLE < status < network.STAT_GOT_IP:
        return f'connecting to {ssid}'
    if status != network.STAT_GOT_IP:
        return f'unexpected wifi {status}'
    else:
        rssi = wlan.status('rssi')
        addr4,_ = wlan.ipconfig('addr4')
        mac = wlan.config('mac')
        amac = []
        for b in mac:
            amac.append(f'{b:02x}')
        mac = ':'.join(amac)
        response  = f'WIFI connected to {ssid}\n'
        response += f'rssi: {rssi}\n'
        response += f'ip:   {addr4}\n'
        response += f'mac:  {mac}\n'
        return response

def help(*args):
    response  = 'Available commands:\n'
    response += ' wifi status - reports current wifi status\n'
    response += ' wifi scan - report available wifi access points and the signal strengths\n'
    response += 'Use "config set wifi.<ssid> <password> to set up wifi access\n'
    response += 'Use "config set hostname" to specify the device network name\n'
    return response
cmd_list = (
    (r'wifi status', status,
        'wifi status                    report current wifi status'),
    (r'wifi scan', scan_ap,
        'wifi scan                      list available wifi access points and their signal strength'),
    (r'wifi help', help,
        'wifi help                      wifi subsystem information'),
)
