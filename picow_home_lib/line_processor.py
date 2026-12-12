import logging
import re

from picow_home_lib import cfg_manager, cmd_processor

log = logging.getLogger(__name__)

async def process(reader, writer, return_key='\n', eof_key=''):

    prompt = '> '
    history = ['']
    history_start = 1
    command = None
    while True:
        # update history from last command
        if command:
            history.insert(-1, command)
            if len(history) > 30:
                history.pop(0)
                history_start += 1

        # update and generate the command line prompt
        prompt = '*> ' if cfg_manager.config_modified else '> '
        writer.write(prompt.encode())
        await writer.drain()

        # collect up keystrokes to get command
        command = ''
        command_index = 0
        history_index = len(history)-1
        while True:
            # look for special key sequences, specifically, ESC [ A-D and ESC [ 3 ~
            sequence = ''
            while True:
                key = await reader.read(1)
                if not key:
                    return                  # reader returning EOF (disconnect)
                if isinstance(key, bytes):
                    key = key.decode()
                sequence += key

                # leading ESC?
                if sequence == '\033':
                    continue

                # ESC followed by [ ?
                if sequence == '\033[':
                    continue

                # in ESC sequence - look for sequence end charactor
                if len(sequence) > 2 and not (ord('@') <= ord(key) <= ord('~')):
                    continue

                # no special processing
                break

            # user requesting disconnect?
            if sequence==eof_key and command=='':
                return

            # line termination - end of command
            if sequence == return_key:
                writer.write(b'\r\n')
                await writer.drain()
                break

            # line editing command sequences
            if sequence == '\033[A':                     # cursor up
                if history_index == 0:
                    writer.write(b'\007')
                else:
                    history_index -= 1
                    command = history[history_index]
                    command_index = len(command)
                    writer.write(b'\r\033[K')      # delete line
                    writer.write(prompt.encode())
                    writer.write(command.encode())

            elif sequence == '\033[B':                   # cursor down
                if history_index == (len(history)-1):
                    writer.write(b'\007')
                else:
                    history_index += 1
                    command = history[history_index]
                    command_index = len(command)
                    writer.write(b'\r\033[K')      # delete line
                    writer.write(prompt.encode())
                    writer.write(command.encode())

            elif sequence == '\033[C':                   # cursor right
                if command_index < len(command):
                    command_index += 1
                    writer.write(sequence.encode())

            elif sequence == '\033[D':                   # cursor left
                if command_index > 0:
                    command_index -= 1
                    writer.write(sequence.encode())

            elif sequence == '\010' or sequence == '\177':    # backspace (destructive)
                if command_index > 0:
                    command_index -= 1
                    command = command[:command_index] + command[command_index+1:]
                    writer.write(b'\010\033[P')    # move left, delete one charactor

            elif sequence == '\033[3~':                  # delete under cursor
                if command_index < len(command):
                    command = command[:command_index] + command[command_index+1:]
                    writer.write(b'\033[P')        # delete one charactor

            else:                                   # insert/add some text
                for k in sequence:
                    if not ord(' ') <= ord(k) <= ord('~'): # MicroPython does not support str.isprintable()
                        continue
                    if command_index != len(command):
                        command = command[:command_index]+k+command[command_index:]
                        writer.write(b'\033[@')    # insert one charactor
                        writer.write(k.encode())
                        command_index += 1
                    else:
                        command += k
                        command_index += 1
                        writer.write(k.encode())

            await writer.drain()

        # clean up the command
        command = command.strip()

        # no command?
        if command == '':
            continue
        # repeat previous command?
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
                writer.write(f'no such event: {event}\n'.encode())
                writer.drain()
                command = None
                continue

        # asking for a specific command from history?
        if result := re.match(r'!(\d+)', command):
            try:
                # MicroPython doesn't support re.fullmatch()
                if result.end() != len(command):
                    assert ValueError
                entry = int(result.group(1))
                if not history_start <= entry < history_start+len(history[:-1]):
                    assert ValueError
                command = history[entry-history_start]
            except ValueError:
                writer.write(f'no such event: {command[1:]}\r\n'.encode())
                await writer.drain()
                command = None
                continue

        # are they asking for history?
        if command.startswith('hist'):
            for n,h in enumerate(history[:-1], history_start):
                writer.write(f'{n} {h}\r\n'.encode())
            await writer.drain()
            continue

        # call cmd_processor
        try:
            response = await cmd_processor.process(command)
            if response:
                writer.write(response.replace('\n', '\r\n').encode())
                await writer.drain()
        except Exception as e:
            log.warning(f'command processing error: {e}')
