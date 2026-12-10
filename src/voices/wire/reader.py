from .contracts import DLE, QUOTABLE, RS, US, Diagnostic, Frame, Phase


class Decoder:
    def __init__(self, *, max_frame=32768, max_cells=8):
        if max_frame < 1 or max_cells < 1:
            raise ValueError('wire limits must be positive')
        self.max_frame = max_frame
        self.max_cells = max_cells
        self.offset = 0
        self.start = 0
        self.phase = Phase.FIELD
        self.diagnostics = []
        self._raw = bytearray()
        self._cells = []
        self._field = bytearray()
        self._fault = None

    def _reset(self):
        self.phase = Phase.FIELD
        self.start = self.offset
        self._raw.clear()
        self._cells.clear()
        self._field.clear()
        self._fault = None

    def _discard(self, code, at, *, quoted=False, boundary=False):
        self._fault = (code, at)
        self._raw.clear()
        self._cells.clear()
        self._field.clear()
        self.phase = Phase.DISCARD_QUOTED if quoted else Phase.DISCARD
        if boundary:
            self._end_discard()

    def _end_discard(self):
        code, at = self._fault
        self.diagnostics.append(Diagnostic(code, self.start, self.offset, at))
        self._reset()

    def _skip(self, byte):
        if self.phase is Phase.DISCARD_QUOTED:
            self.phase = Phase.DISCARD
        elif byte == DLE:
            self.phase = Phase.DISCARD_QUOTED
        elif byte == RS:
            self._end_discard()

    def feed(self, chunk):
        if self.phase is Phase.CLOSED:
            raise ValueError('stream is closed')
        if not isinstance(chunk, bytes):
            raise TypeError('wire chunk must be bytes')
        frames = []
        for byte in chunk:
            at = self.offset
            self.offset += 1
            if self.phase in (Phase.DISCARD, Phase.DISCARD_QUOTED):
                self._skip(byte)
                continue
            quoted = self.phase is Phase.QUOTED
            if len(self._raw) == self.max_frame:
                self._discard('frame_too_long', at, quoted=not quoted and byte == DLE,
                              boundary=not quoted and byte == RS)
                continue
            self._raw.append(byte)
            if quoted:
                if byte in QUOTABLE:
                    self._field.append(byte)
                    self.phase = Phase.FIELD
                else:
                    self._discard('bad_quote', at)
            elif byte == DLE:
                self.phase = Phase.QUOTED
            elif byte == US:
                if len(self._cells) + 1 >= self.max_cells:
                    self._discard('too_many_cells', at)
                else:
                    self._cells.append(bytes(self._field))
                    self._field.clear()
            elif byte == RS:
                cells = (*self._cells, bytes(self._field))
                frames.append(Frame(self.start, self.offset, cells, bytes(self._raw)))
                self._reset()
            else:
                self._field.append(byte)
        return frames

    def finish(self):
        if self.phase is Phase.CLOSED:
            return tuple(self.diagnostics)
        if self._fault is not None:
            self._end_discard()
        elif self.offset != self.start:
            code = 'dangling_quote' if self.phase is Phase.QUOTED else 'unfinished_frame'
            self.diagnostics.append(Diagnostic(code, self.start, self.offset, self.offset))
        self._reset()
        self.phase = Phase.CLOSED
        return tuple(self.diagnostics)
