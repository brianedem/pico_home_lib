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

        # bang commands?
        if command.startswith(('!','^')):
            # repeat previous command?
            if command.startswith('!!'):
                command = history[-2]+command[2:]

            # asking for a specific command from history?
            elif result := re.match(r'!(\d+)$', command):
                entry = int(result.group(1))
                index = entry - history_start
                if 0 <= index < len(history):
                    command = history[index]
                else:
                    command = None  # indicating search failed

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

            # update console with the replacement command
            writer.write(f'\r{prompt}{command}\n'.encode())

        # are they asking for history?
        if command.startswith('hist'):
            for n,h in enumerate(history[:-1], history_start):
                writer.write(f'{n} {h}\r\n'.encode())
            await writer.drain()
            continue

        # comnand interface help
        if command=='?':
            writer.write('Console commands:\n')
            writer.write(' history      - view a numbered list of past commands\n')
            writer.write(' !!           - re-run the last command\n')
            writer.write(' !<prefix>    - re-run a previous command starting with <prefix>\n')
            writer.write(' !<number>    - re-run a specific command\n')
            continue

        # call cmd_processor
        try:
            response = await cmd_processor.process(command)
            if response:
                writer.write(response.replace('\n', '\r\n').encode())
                await writer.drain()
        except Exception as e:
            log.warning(f'command processing error: {e}')
