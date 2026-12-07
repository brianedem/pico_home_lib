import re
import sys
from collections import namedtuple
from io import StringIO

from micropython import const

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

tz_start = _timezone()
tz_end = _timezone()

# timezone 'filesystem' for looking up POSIX specification from filepath
timezones = {
    'UTC': "UTC0",
    'Europe/Berlin':    "CET-1CEST,M3.5.0,M10.5.0/3",
    'Europe/London':    "GMT0BST,M3.5.0/1,M10.5.0",
    'US/Eastern':       "EST5EDT,M3.2.0,M11.1.0/3",
    'US/Central':       "CST6CDT,M3.2.0,M11.1.0/3",
    'US/Mountain':      "MST7MDT,M3.2.0,M11.1.0/3",
    'US/Pacific':       "PST8PDT,M3.2.0,M11.1.0/3",
    'US/Alaska':        "AKST9AKDT,M3.2.0,M11.1.0",
    'US/Hawaii':        "HST10",
}

tzname = ('UTC', None)
timezone = 0
altzone = 0
daylight = 0

# helper function for tzset()
# +-hh[:mm[:ss]]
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

# function to convert a string to an int and return zero for anything else
def _str2int(string):
    return int(string) if isinstance(string, str) else 0

# in the official Python time library tzset() uses os.environ['TZ']
# the MicroPython os library does not include an environ list, so we pass the
# timezone string directly to the tzset function
# All documentation for the POSIX format is wrong in that it implies that the
# start and end rules can only be applied if the dst offset is present - i.e.
#   PST8PDT7,M3.2.0,M11.1.0/3
# Testing of the Python library indicates that start/end rules can be used
# even if there is no dst offset specified
#   PST8PDT,M3.2.0,M11.1.0/3
# General format should be:
#   std offset [dst [offset] [,start[/time], end[/time]]]]
def tzset(tz: str | None):
    global tzname, timezone, altzone, daylight

    # set up UTC as the default
    tzname = ('UTC', None)
    timezone = 0
    altzone = 0
    daylight = 0

    # daylight savings is optional, set up default values
    dst_info = None
    dst_enter = None
    dst_exit = None

    tz = tz.strip()

    # if passed a filepath convert to a POSIX TZ string
    if not tz:
        return
    if tz.startswith(':'):      # : is the indicator for a 'filepath'
        if tz[1:] in timezones:
            tz = timezones[tz]
        else:
            return              # unknown filepath
    elif tz in timezones:       # still could be a filepath
        tz = timezones[tz]

    # parse the POSIX string - start with the 'std offset' part
    st_info = re.match(r'([a-zA-Z]+|<[+-a-zA-Z0-9]+>)(([+-]?)(\d+)(:(\d\d)(:(\d\d))?)?)', tz)
    if st_info is None:
        return  # parse error

    tz = tz[st_info.end():]     # skip over the parsed part
    if tz:                      # dst is optional
        # pattern for 'dst [offset]'
        dst_info = re.match(r'([a-zA-Z]+|<[+-a-zA-Z0-9]+>)(([+-]?)(\d+)(:(\d\d)(:(\d\d))?)?)?', tz)
        if dst_info is None:
            return              # parse error

        tz = tz[dst_info.end():]
        if tz:                  # dst start/end rules are optional
            # pattern for ', start[/time]' and ', end[/time]'
            parse_dst_change = re.compile(r',M(\d+)\.(\d)\.(\d)(/(\d+)(:(\d\d)(:(\d\d))?)?)?')

            dst_enter = parse_dst_change.match(tz)
            if dst_enter is None:
                return          # parse error
            
            tz = tz[dst_enter.end():]
            if len(tz)==0:
                return          # parse error - start/stop rules are a pair

            dst_exit = parse_dst_change.match(tz)
            if dst_exit is None:
                return          # parse error

            tz = tz[dst_exit.end():]
            if len(tz)!=0:
                return          # parse error - there is residual text

    # process the parsed results
    st_name = st_info.group(1).strip('<>')
    timezone = _time_offset(st_info.groups()[2:])

    if dst_info:
        daylight = 1
        # set the daylight standard time name and optional westerly offset
        tzname = (st_name, dst_info.group(1).strip('<>'))
        if dst_info.group(2):   # dst offset is optional
            altzone = _time_offset(dst_info.groups()[2:])
        else:
            altzone = timezone - (60*60)    # default is one hour east

        if dst_enter:
            tz_start.month = _str2int(dst_enter.group(1))
            tz_start.week = _str2int(dst_enter.group(2))
            tz_start.day = _str2int(dst_enter.group(3))
            if dst_enter.group(4):
                tz_start.time = _time_offset(('+',)+dst_enter.groups()[4:])
            else:
                tz_start.time = (2*60*60)    #   02:00:00

            tz_end.month = _str2int(dst_exit.group(1))
            tz_end.week = _str2int(dst_exit.group(2))
            tz_end.day = _str2int(dst_exit.group(3))
            if dst_enter.group(4):
                tz_end.time = _time_offset(('+',)+dst_exit.groups()[4:])
            else:
                tz_end.time = (2*60*60)      #   02:00:00

    else:
        tzname = (st_name, st_name)
        altzone = timezone

# values used by strftime()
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
def _find_offset(year, tz):
    # log.debug(f'{year}, {tz.month}, {tz.week}, {tz.dow}, {tz.time_offset}')
    if tz.week == 5:
        tz.month += 1
    weekday,yearday = gmtime(mktime((year,tz.month,1,0,0,0,0,0,0)))[6:8]
    # log.debug(f'gmtime returns {weekday}, {yearday}')
    # in the timezone specification the day of the week starts with Sunday=0
    # while gmtime() starts the week with Monday=0
    weekday = (weekday + 1) % 7
    # log.debug(f'weekday is adjusted to {weekday}')
    # adjust for dow offset
    yearday += (tz.dow - weekday + 7) % 7
    # log.debug(f'yearday was adjusted by weekday/dow to {yearday}')
    # adjust for week offset
    if tz.week == 5:
        yearday -= 7
    else:
        yearday += (tz.week-1) * 7
    # log.debug(f'yearday was adjusted by week to {yearday}')
    return yearday*24*60*60 + tz.time_offset

struct_time = namedtuple('struct_time', ['tm_year', 'tm_mon', 'tm_mday',
                                         'tm_hour', 'tm_min', 'tm_sec',
                                         'tm_wday', 'tm_yday', 'tm_isdst' ])
# re-definition of localtime
def localtime(seconds=None):
    if seconds is None:
        seconds = time()

    # if dst is not in use then we just use the standard time timezone offset
    lst_seconds = seconds - timezone
    if daylight == 0:
        return struct_time(*gmtime(lst_seconds)[0:8], False)

    # determine the local day of year for DST enter/exit
    year,_,_,_,_,_,_,_ = gmtime(lst_seconds)[0:8]
    dst_start = _find_offset(year, tz_start)
    dst_end = _find_offset(year, tz_end)
    # log.debug(f'{dst_start=}, {dst_end=}')

    # dst for the northern hemisphere
    dst_seconds = seconds - altzone
    isdst = False
    if dst_start < dst_end:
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
    

