"""Exceptions raised by the reader. Every one carries a message meant for humans."""

from __future__ import annotations


class StanfordError(Exception):
    """Base class for all reader errors."""


class StanfordXMLError(StanfordError):
    """The file is not well-formed XML (or an unreadable/oversized archive)."""


class StanfordFormatError(StanfordError):
    """Well-formed XML, but not a StanForD 2010 ``hpr`` file we can read."""


class StanfordVersionError(StanfordFormatError):
    """The ``version`` attribute is missing or not one of the supported major versions."""


class StanfordUnitError(StanfordFormatError):
    """A unit attribute is missing or not one we can convert."""


class StanfordAreaExtraError(StanfordError):
    """``sfr area`` / ``sfr verify`` need the optional ``[area]`` extra (shapely, pyproj)."""


class StanfordAreaError(StanfordError):
    """Area construction or comparison is not possible (no positions, bad declared area ...)."""
