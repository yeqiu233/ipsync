"""Nonblocking exclusive state-directory lock; released when the file closes."""
import os

def lock_exclusive(file):
    if os.name != 'nt':
        import fcntl
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return
    import msvcrt
    file.seek(0, os.SEEK_END)
    if file.tell() == 0:
        file.write('0')
        file.flush()
    file.seek(0)
    try:
        msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError as exc:
        raise BlockingIOError('state directory is locked') from exc
