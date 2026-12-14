import asyncio
import logging

from picow_home_lib import line_processor, system, wlan

log = logging.getLogger(__name__)

TELNET_PORT = 23

# telnet line states
IDLE = 0
SUBSERVICE = 2
SUB_IAC = 3
INFORM = 256

# telnet command codes used in parsing
IAC  = 255      # Interpret as Command escape character
DONT = 254
DO   = 253
WONT = 252
WILL = 251
SB   = 250      # Subnegotiation Begin
NOP  = 241
SE   = 240      # Subnegotiation End

# telnet command names used in decoding
codenames = dict(enumerate((
    'NOP', 'Data Mark', 'Break', 'Interrupt Process', 'Abort output', 'Are You There',
    'Erase character', 'Erase Line', 'Go ahead'), start=241))
negnames = dict(enumerate(('WILL', "WON'T", 'DO', "DON'T"), start=251))

# telnet protocol mechanism codes (and sub-codes)
ECHO        = 1
SGA         = 3
STATUS      = 5
TERMTYPE    = 24
NAWS        = 31
TERMSP      = 32
REMFC       = 33
LINEMODE    = 34
MODE            = 1
EDIT                = 1
XLOC        = 35
AUTOPT      = 37
NEWENV      = 39

# telnet SB options
IS              = 0
SEND            = 1

# telnet protocol mechansim code names used in decoding
optionnames = {
    ECHO: 'Echo',
    SGA   :  'Suppress Go Ahead',
    STATUS: 'Status',
    TERMTYPE: 'Terminal Type',
    NAWS: 'Negotiate About Window Size',
    TERMSP: 'Terminal Speed',
    REMFC: 'Remote Flow Control',
    LINEMODE: 'LINEMODE',
    XLOC: 'X Display Location',
    AUTOPT: 'Authentication Option',
    NEWENV: 'New Environment Option',
}

# filter to process telnet management commands
class telnet_rx:
    def __init__(self, reader, addr, context):
        self.reader = reader
        self.addr = addr
        self.context = context

    def process_subservice(self, sequence):
        if len(sequence)==0:
            return
        cmd = sequence[0]
        if cmd==NAWS and len(sequence)==5:
            wh,wl,hh,hl = list(sequence[1:])
            width = wh*0x100 + wl
            height = hh*0x100 + hl
            self.context['terminal'] = (width,height)

    async def read(self, n=-1):
        state = IDLE
        message = ''
        sub_sequence = []
        while True:
            data = await self.reader.read(n)

            if not data:
                log.debug('empty data')
                break

            b = data[0]
            if state is IDLE:
                if b == IAC:
                    state = IAC
                elif b == 0:        # generated with return char
                    pass
                elif b == 0xa:      # needed to support IOS return key mapping limitation
                    return('\r')
                else:
                    return(chr(b))
            elif state is IAC:
                if b == IAC:
                    state = IDLE
                    message += 'IAC IAC '
                elif b in codenames:
                    state = IDLE
                    message += f'IAC {codenames[b]} '
                elif b in negnames:
                    state = INFORM
                    message += f'IAC {negnames[b]}'
                elif b == SB:
                    state = SB
                    message += 'IAC SB'
                else:
                    state = IDLE
                    message += f'IAC {b} '
            elif state is INFORM:
                state = IDLE
                if b in optionnames:
                    message += f' {optionnames[b]}'
                else:
                    message += f' {b}'
            elif state is SB:
                state = SUBSERVICE
                sub_sequence = [b,]
                if b in optionnames:
                    message += f' {optionnames[b]} '
                else:
                    message += f' {b} '
            elif state is SUBSERVICE:
                if b == IAC:
                    state = SUB_IAC
                else:
                    sub_sequence.append(b)
                    message += f' {b:#x}'
            elif state is SUB_IAC:
                if b == IAC:
                    state = SUBSERVICE
                    sub_sequence.append(b)
                    message += f' {b:#x}'
                elif b == SE:
                    state = IDLE
                    self.process_subservice(sub_sequence)
                    sub_sequence = []
                else:
                    state = IDLE
                    message += ' IAC error '
            else:
                state = IDLE
                message +- ('state decode error')
            if state is IDLE and message:
                log.debug(f'Recevied {message} from {self.addr!r}')
                message = ''
        return ''

# task that handles raw client socket - used per client
async def client_handler(reader, writer):
    log.debug('connection to telnet server started')
    addr = writer.get_extra_info('peername')
    log.debug(f'Conenction from {addr!r}')

    # register this process in the system task list
    task_id = asyncio.current_task()
    context = system.reg_task(task_id, 'telnet session')

    # configure the line and terminal
    asyncio.sleep(1)
    writer.write(bytes((IAC,WILL,ECHO)))

#   writer.write(bytes((IAC,SB,LINEMODE,MODE,0,IAC,SE)))
    # BSD derived telnet ports don't support RFC 1184 LINEMODE subnegotiation
    writer.write(bytes((IAC,WILL,SGA)))
    writer.write(bytes((IAC,DO,SGA)))
    writer.write(bytes((IAC,DONT,LINEMODE)))

    writer.write(bytes((IAC,DO,NAWS)))
    await writer.drain()
    log.debug('telnet line configured')

    # establish filter to process telnet commands
    telnet_reader = telnet_rx(reader, addr, context)

    # set up console handler
    telnet_fmt = logging.Formatter('%(levelname)s:%(name)s:%(message)s\r')
    telnet_handler = logging.StreamHandler(writer)
    telnet_handler.setLevel(logging.INFO)
    telnet_handler.setFormatter(telnet_fmt)
    system.root.addHandler(telnet_handler)

    # process user commands
    await line_processor.process(telnet_reader, writer, return_key='\r', eof_key='\x04')

    # user or peer has disconnected - clean up
    # system.root.removeHandler(telnet_handler) - function missing in MicroPython
    system.root.handlers.remove(telnet_handler)
    log.debug(f'Closing connection to {addr!r}')
    writer.close()
    await writer.wait_closed()
    system.del_task(task_id)

async def telnet_manager():
    while True:
        log.debug('telnet waiting for network')
        await wlan.network_up.wait()
        log.debug('enabling telnet server')

        server = await asyncio.start_server(client_handler, wlan.ip, TELNET_PORT)
        log.debug('telnet server started')

        # need to restart server if network goes down
        await wlan.network_down.wait()
        log.debug('network down - stopping telnet server')
        server.cancel()
        await server.wait_closed()
