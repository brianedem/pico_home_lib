# This is a minimal implemention of the configparser library
# for use in a MicroPython application.

# A configuration file is organized into sections, each containing zero or more objects.
# A new section is introduced with a line continaing the section name inclosed in
# square brackets ([]). The section header may be indented, and leading/training spaces
# within the brackets will be stripped
# An object specification consists of a line containing the object name, an '=', and a value.
# The value is treated as a string. leading/trailing spaces around the object name and value
# will be stripped. The assignment may be indented.
# Comments, introduced with a '#' or ';', are allowed on otherwise empty lines, and may be indented
# 
# The .ini file is parsed into a dictonary indexed by section name. Each section entry contains
# a dictonary indexed by object name and contains the object value.
# 
# Limitations:
# Sections can only be created using the add_section() method.
# Quotes are not recognized in option values and will become part of the value
# Interpolation is not supported for option values
#
# Enhancements:
# The overall organization of configuration file (including comments) is preserved in an outline.
# An option is available to use the outline when writing a configuration file.
# 
# Implementation notes:
# Writing a file guided by the outline will step through the sections in the order that they
# appeared when read. Removed sections will be skipped and new sections will be appended to the
# end of the file.
# Within a section the options will have the same ordering as when read. Removed options will
# be skipped, and new options will be added to the end of the section.

import re

_SECTION = 0
_OPTION = 1
_COMMENT = 2

import logging

log = logging.getLogger(__name__)

class NoSectionError(Exception):
    def __init__(self, section):
        super().__init__(f'No section: {section!r}')

class DuplicateSectionError(Exception):
    def __init__(self, section, source=None, lineno=None):
        msg = [repr(section), " already exists"]
        if source is not None:
            message = ["While reading from ", repr(source)]
            if lineno is not None:
                message.append(f' [line {lineno:2d}]')
            message.append(": section ")
            message.extend(msg)
            msg = message
        else:
            msg.insert(0, "Section ")
        super().__init__("".join(msg))

class DuplicateOptionError(Exception):
    def __init__(self, section, option, source=None, lineno=None):
        msg = [repr(option), " in section ", repr(section), " already exists"]
        if source is not None:
            message = ["While reading from ", repr(source)]
            if lineno is not None:
                message.append(f" [line {lineno:2d}]")
            message.append(": option ")
            message.extend(msg)
            msg = message
        else:
            msg.insert(0, "Option ")
        super().__init__(f"Option '{option}' in section '{section}' already exists")

class NoOptionError(Exception):
    def __init__(self, option, section):
        super().__init__(f"No option {option!r} in section: {section!r}")

class MissingSectionHeaderError(Exception):
    def __init__(self, filename, lineno, line):
        super().__init__(f"File contains no section headers.\nfile: {filename!r}, line {lineno:d}\n{line!r}")

class ParsingError(Exception):
    def __init__(self, source, lineno):
        super().__init__(f"Source contains parsing errors: {source!r}, line {lineno}")

_UNSET = object()

class ConfigParser:
    def __init__ (self):
        self._sections = {}
        self._proxies = {}          # used to access section options using dunders
        self.modified = False       # indicate in console prompt when this is set
        self.outline = []           # template used when updating configuration file

    def sections(self):
        return list(self._sections.keys())

    def add_section(self, section):
        if type(section) is not str:
            raise TypeError("section names must be strings")
        if section in self._sections:
            raise DuplicateSectionError(section)
        self._sections[section] = {}
        self._proxies[section] = SectionProxy(self, section)
        self.modified = True

    def has_section(self, section):
        return section in self._sections

    def options(self, section):
        try:
            opts = self._sections[section].copy()
        except KeyError:
            raise NoSectionError(section) from None
        return list(opts.keys())

    # simplified to work within the limitations of the simplified
    # re library in MicroPython
    _SECT_TMPL = r'\s*\[\s*([^\s].*?)\s*\]'
    _OPT_TMPL = r'\s*([^=]+?)\s*(=)\s*(\S+(?:\s+\S+)*)\s*'
    SECTCRE = re.compile(_SECT_TMPL)
    OPTCRE = re.compile(_OPT_TMPL)

    def read_file(self, f, source=None):
        # comment pattern
        cp = re.compile(r'[#;]')

        if source is None:
            try:
                source = f.name
            except AttributeError:
                source = '<???>'

        section = None

        for line_no, line in enumerate(f, start=1):
            line = line.strip()

            if mo := self.SECTCRE.match(line):     # section match
                section = mo.group(1)
                self.add_section(section)
                self.outline.append((_SECTION,section))

            elif mo := self.OPTCRE.match(line):   # unquoted option value assignment
                if section is None:
                    raise MissingSectionHeaderError(source, line_no, line)
                option, _, value = mo.groups()
                if option in self._sections[section]:
                    raise DuplicateOptionError(section, option)

                self.set(section, option, value)
                self.outline.append((_OPTION,option))

            elif m := cp.match(line):   # comment
                self.outline.append((_COMMENT,line))

            elif line == '':            # blank line
                self.outline.append((_COMMENT,''))

            else:
                raise ParsingError(source, line_no)

    def get(self, section, option, fallback=_UNSET):
        try:
            d = self._sections[section]
        except NoSectionError:
            if fallback is _UNSET:
                raise
            else:
                return fallback
        option = self.optionxform(option)
        try:
            value = d[option]
        except KeyError:
            if fallback is _UNSET:
                raise NoOptionError(option, section)
            return fallback
        return value

    def getint(self, section, option, fallback=None):
        try:
            return int(self.get(section, option))
        except (NoSectionError, NoOptionError):
            if fallback is None:
                raise
            return fallback

    def optionxform(self, optionstr):
        return optionstr.lower()

    def has_option(self, section, option):
        if section not in self._sections:
            return False
        else:
            option = self.optionxform(option)
            return option in self._sections[section]

    def set(self, section, option, value):
        if type(value) is not str:
            raise TypeError("option values must be strings")
        try:
            sectdict = self._sections[section]
        except KeyError:
            raise NoSectionError(section) from None
        sectdict[self.optionxform(option)] = value
        self.modified = True

    def write(self, fd, space_around_delimiters=True, with_comments=False):
        if space_around_delimiters:
            d = ' = '
        else:
            d = '='

        # original output, suitable for dumping to console
        if not with_comments:
            for section in self._sections:
                options = self._sections[section]
                fd.write(f'[{section}]\n')
                for option,value in options.items():
                    fd.write(f'{option}{d}{value}\n')

        # enhanced output using outline collected while reading source configuration file
        # TODO this needs to be moved to a parent file that augments this library
        else:
            shadow_values = self._sections.copy()
            section = None
            options = {}

            # output sections, options, and comments based on the outline
            for line_type,line_value in self.outline:
#               print(line_type, line_value)
                if line_type is _SECTION:
                    # before starting the next section emit any remaining options
                    # from previous section
                    for option, value in options.items():
                        fd.write(f'{option}{d}{value}\n')
                            
                    # set up for the next section
                    if line_value in self._sections:
                        section = line_value
                        options = shadow_values.pop(section, {})
                        fd.write(f'[{section}]\n')
                    else:
                        section = None  # section was deleted
                        options = {}
                elif line_type is _OPTION:
                    option = line_value
                    value = options.pop(option, None)
                    if value is None:
                        pass            # option was deleted
                    else:
                        fd.write(f'{option}{d}{value}\n')
                else:
                    comment = line_value
                    fd.write(f'{comment}\n')   # add the comment

            # end of the outline - see if the last section has any more options
            for option, value in options:
                fd.write(f'{option}{d}{value}\n')

            # any remaining non-empty sections in shadow values are new and need to be output
            for section,options in shadow_values.items():
                fd.write(f'[{section}]\n')
                for option,value in options.items():
                    fd.write(f'{option}{d}{value}\n')

    def remove_option(self, section, option):
        try:
            sectdict = self._sections[section]
        except KeyError:
            raise NoSectionError(section) from None
        option = self.optionxform(option)
        existed = option in sectdict
        if existed:
            del sectdict[option]
            self.modified = True
        return existed
            
    def remove_section(self, section):
        existed = section in self._sections
        if existed:
            del self._sections[section]
            del self._proxies[section]
            self.modified = True
        return existed

    def __getitem__(self, key):
        if not self.has_section(key):
            raise KeyError(key)
        return(self._proxies[key])

    def __contains__(self, key):
        return self.has_section(key)

    def __len__(self):
        return len(self._sections)

    def __iter__(self):
        return self._sections.keys().__iter__()

class SectionProxy:
    def __init__(self, parser, name):
        self._parser = parser
        self._name = name

    def __repr__(self):
        return f'<Section: {self._name}>'

    def __getitem__(self, key):
        if not self._parser.has_option(self._name, key):
            raise KeyError(key)
        return self._parser.get(self._name, key)

    def __setitem__(self, key, value):
        return self._parser.set(self._name, key, value)

    def __delitem__(self, key):
        if not (self._parser.has_option(self._name, key) and
                self._parser.remove_option(self._name, key)):
            raise KeyError(key)

    def __contains__(self, key):
        return self._parser.has_option(self._name, key)

    def __len__(self):
        return len(self._parser.options(self._name))

    def __iter__(self):
        return self._parser.options(self._name).__iter__()
