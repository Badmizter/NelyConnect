"""
NelyConnect - shared clipboard (copy on one computer, paste on the other).

Uses each system's own clipboard so it works with every app:
  Windows : Win32 clipboard (text + images, e.g. Win+Shift+S screenshots)
  macOS   : NSPasteboard   (text + images, e.g. Cmd+Shift+Ctrl+4 screenshots)
  Linux   : handled by the app's Tk clipboard (text only) - see nelyconnect.py

Change detection is cheap (Windows sequence number / macOS changeCount), so the
clipboard is checked a few times a second without reading it every time.
"""
import hashlib
import io
import logging
import subprocess
import sys
import threading
import time

log = logging.getLogger("nelyconnect")

IS_WIN = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"
MAX_TEXT = 5 * 1024 * 1024
MAX_IMAGE = 40 * 1024 * 1024


def _png_from(img):
    out = io.BytesIO()
    img.save(out, "PNG")
    return out.getvalue()


# --------------------------------------------------------------------------- Windows

class WinClipboard:
    CF_UNICODETEXT, CF_DIB = 13, 8

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self.c = ctypes
        u = ctypes.WinDLL("user32", use_last_error=True)
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        u.OpenClipboard.argtypes = [wintypes.HWND]
        u.OpenClipboard.restype = wintypes.BOOL
        u.CloseClipboard.restype = wintypes.BOOL
        u.EmptyClipboard.restype = wintypes.BOOL
        u.GetClipboardData.argtypes = [wintypes.UINT]
        u.GetClipboardData.restype = wintypes.HANDLE
        u.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
        u.SetClipboardData.restype = wintypes.HANDLE
        u.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
        u.IsClipboardFormatAvailable.restype = wintypes.BOOL
        u.GetClipboardSequenceNumber.restype = wintypes.DWORD
        u.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
        u.RegisterClipboardFormatW.restype = wintypes.UINT
        k.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
        k.GlobalAlloc.restype = wintypes.HGLOBAL
        k.GlobalLock.argtypes = [wintypes.HGLOBAL]
        k.GlobalLock.restype = ctypes.c_void_p
        k.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
        self.u, self.k = u, k
        self.cf_png = u.RegisterClipboardFormatW("PNG")

    def token(self):
        return int(self.u.GetClipboardSequenceNumber())

    def _open(self):
        for _ in range(20):                      # another app may hold it for a moment
            if self.u.OpenClipboard(None):
                return True
            time.sleep(0.03)
        return False

    def read(self):
        if self.u.IsClipboardFormatAvailable(self.CF_UNICODETEXT):
            if not self._open():
                return None
            try:
                h = self.u.GetClipboardData(self.CF_UNICODETEXT)
                if not h:
                    return None
                p = self.k.GlobalLock(h)
                try:
                    text = self.c.wstring_at(p)
                finally:
                    self.k.GlobalUnlock(h)
                return ("text", text)
            finally:
                self.u.CloseClipboard()
        if self.u.IsClipboardFormatAvailable(self.CF_DIB) or self.u.IsClipboardFormatAvailable(17):
            from PIL import Image, ImageGrab
            img = ImageGrab.grabclipboard()
            if isinstance(img, Image.Image):
                return ("image", _png_from(img))
        return None

    def _set(self, fmt, data):
        h = self.k.GlobalAlloc(0x0002, len(data))          # GMEM_MOVEABLE
        p = self.k.GlobalLock(h)
        self.c.memmove(p, data, len(data))
        self.k.GlobalUnlock(h)
        self.u.SetClipboardData(fmt, h)                    # the clipboard now owns h

    def write_text(self, text):
        if not self._open():
            raise OSError("clipboard busy")
        try:
            self.u.EmptyClipboard()
            self._set(self.CF_UNICODETEXT, (text + "\0").encode("utf-16-le"))
        finally:
            self.u.CloseClipboard()

    def write_image(self, png):
        from PIL import Image
        img = Image.open(io.BytesIO(png))
        bmp = io.BytesIO()
        img.convert("RGB").save(bmp, "BMP")
        dib = bmp.getvalue()[14:]                          # BMP file minus its 14-byte file header
        if not self._open():
            raise OSError("clipboard busy")
        try:
            self.u.EmptyClipboard()
            self._set(self.CF_DIB, dib)                    # every app understands this
            if self.cf_png:
                self._set(self.cf_png, png)                # keeps transparency where supported
        finally:
            self.u.CloseClipboard()


# --------------------------------------------------------------------------- macOS

class MacClipboard:
    TEXT, PNG, TIFF = "public.utf8-plain-text", "public.png", "public.tiff"

    def __init__(self):
        from AppKit import NSPasteboard
        from Foundation import NSData
        self.pb = NSPasteboard.generalPasteboard()
        self.NSData = NSData

    def token(self):
        return int(self.pb.changeCount())

    def read(self):
        s = self.pb.stringForType_(self.TEXT)
        if s is not None:
            return ("text", str(s))
        d = self.pb.dataForType_(self.PNG)
        if d is not None and d.length():
            return ("image", bytes(d))
        d = self.pb.dataForType_(self.TIFF)
        if d is not None and d.length():
            from PIL import Image
            return ("image", _png_from(Image.open(io.BytesIO(bytes(d)))))
        return None

    def write_text(self, text):
        self.pb.clearContents()
        self.pb.setString_forType_(text, self.TEXT)

    def write_image(self, png):
        from PIL import Image
        tiff = io.BytesIO()
        Image.open(io.BytesIO(png)).save(tiff, "TIFF")
        self.pb.clearContents()
        self.pb.setData_forType_(self.NSData.dataWithBytes_length_(png, len(png)), self.PNG)
        t = tiff.getvalue()
        self.pb.setData_forType_(self.NSData.dataWithBytes_length_(t, len(t)), self.TIFF)


class MacPbcopyClipboard:
    """Fallback without AppKit: text only, via pbcopy / pbpaste."""
    ENV = {"LANG": "en_US.UTF-8", "LC_ALL": "en_US.UTF-8"}

    def token(self):
        return hashlib.sha1(self._paste().encode("utf-8", "replace")).hexdigest()

    def _paste(self):
        return subprocess.run(["pbpaste"], capture_output=True, env=self.ENV).stdout.decode("utf-8", "replace")

    def read(self):
        t = self._paste()
        return ("text", t) if t else None

    def write_text(self, text):
        subprocess.run(["pbcopy"], input=text.encode("utf-8"), env=self.ENV)

    def write_image(self, png):
        raise OSError("images need the full Mac app build")


def native_clipboard():
    """The system clipboard backend for this computer, or None (Linux uses Tk)."""
    try:
        if IS_WIN:
            return WinClipboard()
        if IS_MAC:
            try:
                return MacClipboard()
            except Exception:
                return MacPbcopyClipboard()
    except Exception:
        log.exception("Native clipboard unavailable")
    return None


# --------------------------------------------------------------------------- sync

def _digest(kind, data):
    raw = data.encode("utf-8", "replace") if isinstance(data, str) else data
    return kind + ":" + hashlib.sha1(raw).hexdigest()


class ClipSync(threading.Thread):
    """Watches this computer's clipboard and sends changes; applies changes received."""

    def __init__(self, cfg, backend, send_text, send_image):
        super().__init__(daemon=True, name="clipboard")
        self.cfg = cfg
        self.b = backend
        self.send_text = send_text           # fn(text)
        self.send_image = send_image         # fn(png bytes)
        self.last_token = None
        self.last_digest = None              # what we last sent OR received -> never echo it
        self.lock = threading.Lock()

    def _snapshot(self):
        try:
            item = self.b.read()
        except Exception:
            log.exception("Clipboard read failed")
            return None
        return item

    def run(self):
        self.last_token = self.b.token()
        first = self._snapshot()
        if first:
            self.last_digest = _digest(*first)   # don't send what was copied before we started
        while True:
            time.sleep(0.4)
            try:
                if not self.cfg.get("share_clipboard"):
                    self.last_token = self.b.token()
                    continue
                tok = self.b.token()
                if tok == self.last_token:
                    continue
                self.last_token = tok
                item = self._snapshot()
                if not item:
                    continue
                kind, data = item
                d = _digest(kind, data)
                with self.lock:
                    if d == self.last_digest:
                        continue                  # it's what we just pasted in from the other side
                    self.last_digest = d
                if kind == "text" and 0 < len(data) <= MAX_TEXT:
                    threading.Thread(target=self._safe, args=(self.send_text, data), daemon=True).start()
                elif kind == "image" and len(data) <= MAX_IMAGE:
                    threading.Thread(target=self._safe, args=(self.send_image, data), daemon=True).start()
            except Exception:
                log.exception("Clipboard watch")
                time.sleep(2)

    @staticmethod
    def _safe(fn, data):
        try:
            fn(data)
        except Exception as e:
            log.info("Clipboard send failed: %s", e)

    def apply(self, kind, data, force=False):
        """Put something on this clipboard (received from the other computer, or force=True
        for a local copy such as the Phone window's 'Copy link')."""
        if not force and not self.cfg.get("share_clipboard"):
            return
        with self.lock:
            self.last_digest = _digest(kind, data)
        try:
            if kind == "text":
                self.b.write_text(data)
            else:
                self.b.write_image(data)
            self.last_token = self.b.token()
        except Exception:
            log.exception("Clipboard write failed")
