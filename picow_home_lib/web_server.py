import asyncio
import logging
import re

from picow_home_lib import cfg_manager, system, wlan

log = logging.getLogger(__name__)

config = cfg_manager.config
hostname = ''

HTTP_PORT = 80
apis = {}
root = '/data/www/'

def add_api(name, function):
    apis[name] = function

html_head = """<!DOCTYPE html>
<html>
    <head> <title>{0}</title> </head>
    <body> <h1>{1}</h1>
        <pre style="font-size:3vw;">
"""
html_tail = """
        </pre>
    </body>
</html>
"""
errorMessages = {
    400:'Bad Request',
    404:'Not Found',
    405:'Method Not Allowed',
    413:'Content Too Large',
    }

async def respondError(writer, code, explain=None):
    try :
        message = f'HTTP/1.0 {code} {errorMessages[code]}\r\nContent-type: text/html\r\n\r\n'
        if explain :
            message += f'<!DOCTYPE html><html><head><title>{errorMessages[code]}</title></head>'
            message += f'<body><center><h1>{explain}</h1></center></body></html>\r\n'
        writer.write(message.encode())
        await writer.drain()

    except Exception as e:
        log.error(f'{e} while generating error response')

_UNSAFE_URL_BYTES_TO_REMOVE = ['\t', '\r', '\n']

        # "scheme://netloc/path;parameters?query#fragment",
        #  where query is <item>=<value>[&<item>=<value>]*
        # note: I have only seen /path
#                        |      scheme         |    netloc      |  path   |   query     | fragment |
_urlparse = re.compile(r'(?:([a-zA-Z0-9+.-]+):)?(?://([^/?#]+))?(/[^?#]*)(?:\?([^#]*))?(?:#(.*))?')

def parse_header(header):
    headers = {}
    for line in header.decode().splitlines():
        if ':' in line:
            key, value = line.split(':', 1)
            headers[key.strip().lower()] = value.strip()
    return headers

async def client_handler(reader, writer):
    log.debug('connection to web server started')
    addr = writer.get_extra_info('peername')
    log.debug(f'Connection from {addr!r}')

    task_id = asyncio.current_task()
    system.reg_task(task_id, 'web session')

    try:
        # get the request and verify that it is not too large
        request = await reader.read(1024)
        if len(request)==1024:
            log.error('request too large - rejecting')
            await respondError(writer, 413)
            return

        print(request)
        # parse the request
        response = ''
        try:
            header, body = request.split(b'\r\n\r\n', 1)
        except ValueError :
            await respondError(writer,400, 'Unable to detect blank line separating header from body')
            return

        # Separate the request line from the header lines
        request_line, header_block = header.split(b'\r\n', 1)
        try:
            (method, url, version) = request_line.split()
        except ValueError:
            await respondError(writer,400, 'Missing request parameter')
            return

        # process the URL
        # TODO add code to strip leading spaces ([\x00-\x20])

        url = url.decode()
        for b in _UNSAFE_URL_BYTES_TO_REMOVE:
            url = url.replace(b, "")
            #scheme = scheme.replace(b, "")

        # parse URL
        result = _urlparse.match(url)
        if not result:
            await respondError(writer,400, 'Badly formed URL')
            return

        # convert None results to empty strings
        scheme, netloc, path, query, fragment = ['' if x is None else x for x in result.groups()]

        # remap the default index
        if path == '/':
            path = '/index.html'

        # check for dynamic pages
        if path.startswith('/api/'):
            api = path[5:]
            if '/' in api:
                api, path = path.split('/', 1)
            else:
                path = ''

            if api in apis:
                f = apis[api]

                # assemble the request and header info into a dictionary
                environ = parse_header(header_block)
                environ.update({'REQUEST_METHOD': method, 'QUERY_STRING': query, 'PATH_INFO': path})


                response = f(environ, body)

                # if api is a coroutine we need to run it
                if hasattr(response, 'send'):
                    response = await response

                # api returns errors as an integer
                if isinstance(response, int):
                    await respondError(writer, response)
                    return
            else:
                await respondError(writer, 404, 'Unsupported API')
                return

        # static pages
        elif method == b'GET':
            path = root + path
            response = 'HTTP/1.0 200 OK\r\nContent-type: text/html\r\n\r\n'
            try:
                with open(path, 'r') as fd:
                    response += fd.read()
            except Exception:
                await respondError(writer, 404, 'File not Found')
                return

        else:
            await respondError(writer,405, 'Only GET method supported on static files')
            return

        # send the response
        try:
            writer.write(response.encode())

        except Exception as e:
                log.error(f'{e} while responding to request')

    finally:
        await writer.drain()
        writer.close()
        await writer.wait_closed()
        system.del_task(task_id)

async def server(task_name):
    global hostname
    await wlan.network_up.wait()
    hostname = cfg_manager.config.get('SYSTEM', 'hostname', fallback='home_lib_default')

    s = await asyncio.start_server(client_handler, wlan.ip, HTTP_PORT)
    system.reg_task(s, task_name)

