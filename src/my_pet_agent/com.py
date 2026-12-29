"""Call Windows objects (COM) without a package for it."""

import ctypes
import uuid
from ctypes import wintypes


class Com:
    """A Windows object whose methods are called by their place in the interface."""

    def __init__(self, pointer: ctypes.c_void_p) -> None:
        self._pointer = pointer
        self._methods = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]

    def call(self, place: int, *given) -> None:
        """Raises OSError when the method fails."""
        kinds = (type(value) for value in given)
        method = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, *kinds)
        method(self._methods[place])(self._pointer, *given)

    def get(self, place: int, *given, gives: type = ctypes.c_void_p):
        """The same, for a method that ends with a place for its result."""
        result = gives()
        self.call(place, *given, ctypes.pointer(result))
        return Com(result) if gives is ctypes.c_void_p else result.value

    def __del__(self) -> None:
        ctypes.WINFUNCTYPE(wintypes.ULONG, ctypes.c_void_p)(self._methods[2])(self._pointer)


def id_of(text: str) -> ctypes.Array:
    return ctypes.create_string_buffer(uuid.UUID(text).bytes_le, 16)


def pointer_to(buffer: ctypes.Array) -> ctypes.c_void_p:
    return ctypes.c_void_p(ctypes.addressof(buffer))
