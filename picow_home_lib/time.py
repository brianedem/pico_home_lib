import sys
from micropython import const
import re
from io import StringIO
from collections import namedtuple

_path = sys.path
sys.path = ()
try:
    from time import *
finally:
    sys.path = _path
    del _path
# micropython does not include the entire time library so this file includes some of the missing bits
#
# strftime()
# pulled from a micropython "extension", this routine implements a subset of the cpython function.
# most importantly, the time parameter is not optional
#
# localtime()
# this routine uses the timezone info to generate its output
# the generated 9-element named tuple includes the tm_isdst value
# the output does not include the tm_zone element, but the zone information can be
# obtained using tzname[tm_isdst]
#
# _timezone, tzset()
# localtime() requires knowledge about the local timezone and daylight savings rules, so the
# file includes the _timezone structure which is used by localtime() to properly format the time
# tzset() uses a POSIX-style specification to indicate when daylight savings time starts and ends
# and the offset from UCT.
# The timezones dictonary provides specifications for US areas

class _timezone:
    st_name = 'UTC'
    st_offset = 0
    dst_offset = None

timezones = {
    'GMT': "GMT+0:00:00",
    'PT': "PST8PDT,M3.2.0,M11.1.0/3",
    'US/Eastern':  "EST5EDT,M3.2.0,M11.1.0/3",
    'US/Central':  "CST6CDT,M3.2.0,M11.1.0/3",
    'US/Mountain': "MST7MDT,M3.2.0,M11.1.0/3",
    'US/Pacific':  "PST8PDT,M3.2.0,M11.1.0/3",
    'US/Hawaii':   "HAST10",
}

tzname = ('UTC', None)

# helper function for tzset()
def _time_offset(groups):
    hours = 0
    minutes = 0
    seconds = 0
    if groups[1]:
        hours = int(groups[1])
        if groups[2]:
            minutes = int(groups[3])
            if groups[4]:
                seconds = int(groups[5])
    else:
        hours = 2
    total_seconds = (hours*60 + minutes)*60 + seconds
    if groups[0]=='-':
        return -total_seconds
    else:
        return total_seconds

def tzset(tz: str | None) -> str:
    global tzname
    response = ''
    if not tz:
        return 'no timezone specified - default to UTC'
    if tz in timezones:
        tz = timezones[tz]
    else:
        return f'unknown timezone {tz}'
    # parse tz to determine next dst change
    # use try/except to detect failed match rather than checking for None response
    try:
        parse_tz_info = re.compile(r'([a-zA-Z]+|<[+-a-zA-Z0-9]+>)(([+-]?)(\d+)(:(\d\d)(:(\d\d))?)?)?')
        parse_dst_change = re.compile(r',M(\d+)\.(\d)\.(\d)(/(\d+)(:(\d\d)(:(\d\d))?)?)?')
        st_info = parse_tz_info.match(tz)
        end = st_info.end()         # type: ignore
        dst_info = parse_tz_info.match(tz[end:])
        end += dst_info.end()       # type: ignore
        dst_enter = parse_dst_change.match(tz[end:])
        end += dst_enter.end()      # type: ignore
        dst_exit = parse_dst_change.match(tz[end:])
    except:
        response = 'error while parsing timezone information - defaulting to UTC'
        tzname = ('UTC', None)
        _timezone.st_offset = 0
        _timezone.dst_offset = None
        return response

    st_name = st_info.group(1).strip('<>')          # type: ignore
    _timezone.st_offset = _time_offset(st_info.groups()[2:])# type: ignore

    dst_name = dst_info.group(1).strip('<>')# type: ignore
    if dst_info.group(2):
        _timezone.dst_offset = _time_offset(dst_info.groups()[2:])
    else:
        _timezone.dst_offset = _timezone.st_offset - (60*60)

    tzname = (st_name, dst_name)

    _timezone.start_month = int(dst_enter.group(1))
    _timezone.start_week = int(dst_enter.group(2))
    _timezone.start_day = int(dst_enter.group(3))
    _timezone.start_time = _time_offset(('+',)+dst_enter.groups()[4:])

    _timezone.end_month = int(dst_exit.group(1))
    _timezone.end_week = int(dst_exit.group(2))
    _timezone.end_day = int(dst_exit.group(3))
    _timezone.end_time = _time_offset(('+',)+dst_exit.groups()[4:])

    return response


_TS_YEAR = const(0)
_TS_MON = const(1)
_TS_MDAY = const(2)
_TS_HOUR = const(3)
_TS_MIN = const(4)
_TS_SEC = const(5)
_TS_WDAY = const(6)
_TS_YDAY = const(7)
_TS_ISDST = const(8)

_WDAY = const(("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"))
_MDAY = const(
    (
        "January",
        "February",
        "March",
        "April",
        "May",
        "June",
        "July",
        "August",
        "September",
        "October",
        "November",
        "December",
    )
)

# added function
def strftime(datefmt, ts):

    fmtsp = False
    ftime = StringIO()
    for k in datefmt:
        if fmtsp:
            if k == "a":
                ftime.write(_WDAY[ts[_TS_WDAY]][0:3])
            elif k == "A":
                ftime.write(_WDAY[ts[_TS_WDAY]])
            elif k == "b":
                ftime.write(_MDAY[ts[_TS_MON] - 1][0:3])
            elif k == "B":
                ftime.write(_MDAY[ts[_TS_MON] - 1])
            elif k == "d":
                ftime.write("%02d" % ts[_TS_MDAY])
            elif k == "H":
                ftime.write("%02d" % ts[_TS_HOUR])
            elif k == "I":
                ftime.write("%02d" % (ts[_TS_HOUR] % 12))
            elif k == "j":
                ftime.write("%03d" % ts[_TS_YDAY])
            elif k == "m":
                ftime.write("%02d" % ts[_TS_MON])
            elif k == "M":
                ftime.write("%02d" % ts[_TS_MIN])
            elif k == "P":
                ftime.write("AM" if ts[_TS_HOUR] < 12 else "PM")
            elif k == "S":
                ftime.write("%02d" % ts[_TS_SEC])
            elif k == "w":
                ftime.write(str(ts[_TS_WDAY]))
            elif k == "y":
                ftime.write("%02d" % (ts[_TS_YEAR] % 100))
            elif k == "Y":
                ftime.write(str(ts[_TS_YEAR]))
            else:
                ftime.write(k)
            fmtsp = False
        elif k == "%":
            fmtsp = True
        else:
            ftime.write(k)
    val = ftime.getvalue()
    ftime.close()
    return val

# helper function for localtime()
def _find_offset(year, month, week, dow, time_offset):
    # log.debug(f'{year}, {month}, {week}, {dow}, {time_offset}')
    if week == 5:
        month += 1
    weekday,yearday = gmtime(mktime((year,month,1,0,0,0,0,0,0)))[6:8]
    # log.debug(f'gmtime returns {weekday}, {yearday}')
    # in the timezone specification the day of the week starts with Sunday=0
    # while gmtime() starts the week with Monday=0
    weekday = (weekday + 1) % 7
    # log.debug(f'weekday is adjusted to {weekday}')
    # adjust for dow offset
    yearday += (dow - weekday + 7) % 7
    # log.debug(f'yearday was adjusted by weekday/dow to {yearday}')
    # adjust for week offset
    if week == 5:
        yearday -= 7
    else:
        yearday += (week-1) * 7
    # log.debug(f'yearday was adjusted by week to {yearday}')
    return yearday*24*60*60 + time_offset

struct_time = namedtuple('struct_time', ['tm_year', 'tm_mon', 'tm_mday',
                                         'tm_hour', 'tm_min', 'tm_sec',
                                         'tm_wday', 'tm_yday', 'tm_isdst' ])
# re-definition of localtime
def localtime(seconds=None):
    if seconds is None:
        seconds = time()

    # if dst is not in use then we just use the standard time timezone offset
    lst_seconds = seconds - _timezone.st_offset
    if _timezone.dst_offset is None:
        return struct_time(*gmtime(lst_seconds)[0:8], False)

    # determine the local day of year for DST enter/exit
    year,_,_,_,_,_,_,yearday = gmtime(lst_seconds)[0:8]
    dst_start = _find_offset(year, _timezone.start_month, _timezone.start_week, _timezone.start_day, _timezone.start_time)
    dst_end = _find_offset(year, _timezone.end_month, _timezone.end_week, _timezone.end_day, _timezone.end_time)
    # log.debug(f'{dst_start=}, {dst_end=}')

    # dst for the northern hemisphere
    dst_seconds = seconds - _timezone.dst_offset
    isdst = False
    if _timezone.start_month < _timezone.end_month:
        seconds_into_year = lst_seconds - mktime((year,1,1,0,0,0,0,0,0))
        if seconds_into_year < dst_start:
            isdst = False
        elif seconds_into_year < dst_end:
            isdst = True
        else:
            isdst = False
    else:
        seconds_into_year = dst_seconds - mktime((year,1,1,0,0,0,0,0,0))
        if seconds_into_year < dst_end:
            isdst = True
        elif seconds_into_year < dst_start:
            isdst = False
        else:
            isdst = True
    if isdst:
        loctime = struct_time(*gmtime(dst_seconds)[0:8], isdst)
    else:
        loctime = struct_time(*gmtime(lst_seconds)[0:8], isdst)
    return loctime
    

