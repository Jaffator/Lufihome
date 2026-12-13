"""Real OS threads under gevent's monkey patching.

Under gevent, threading.Thread is a greenlet of the hub of the thread that
starts it. An alarm is raised in RPi.GPIO's own C thread, which no hub ever
runs, so a greenlet started there never runs at all (the lost alarm pushes of
#18). Work started from there must go to a real OS thread. Outside gevent
(tests, scripts) these are the plain stdlib objects.
"""
import _thread
import queue
import threading
import time


def original(module, name, default):
    """The stdlib object gevent's monkey patching replaced (or default)."""
    try:
        from gevent import monkey
        return monkey.get_original(module, name)
    except ImportError:
        return default


sleep = original('time', 'sleep', time.sleep)
Lock = original('threading', 'Lock', threading.Lock)


def start(fn, *args):
    """Run fn(*args) in a new real OS thread. Errors are printed, never raised."""
    def run():
        try:
            fn(*args)
        except Exception as err:
            print(f'{getattr(fn, "__name__", fn)} failed: {err!r}')
    original('_thread', 'start_new_thread', _thread.start_new_thread)(run, ())


def run_all(fns):
    """Call every fn at the same time, each in its own real OS thread; their
    results in order. The first exception raised by any of them is raised."""
    if len(fns) <= 1:
        return [fn() for fn in fns]
    done = original('queue', 'SimpleQueue', queue.SimpleQueue)()

    def call(i, fn):
        try:
            done.put((i, True, fn()))
        except BaseException as err:
            done.put((i, False, err))

    starter = original('_thread', 'start_new_thread', _thread.start_new_thread)
    for i, fn in enumerate(fns):
        starter(call, (i, fn))
    results = [None] * len(fns)
    failure = None
    for _ in fns:
        i, ok, value = done.get()
        if ok:
            results[i] = value
        elif failure is None:
            failure = value
    if failure is not None:
        raise failure
    return results


class Worker:
    """One long-lived real OS thread running jobs in order (started lazily)."""

    def __init__(self, name):
        self.name = name
        self._jobs = None
        self._lock = Lock()

    def put(self, fn, *args):
        with self._lock:
            if self._jobs is None:
                self._jobs = original('queue', 'SimpleQueue', queue.SimpleQueue)()
                start(self._work, self._jobs)
        self._jobs.put((fn, args))

    def _work(self, jobs):
        while True:
            fn, args = jobs.get()
            try:
                fn(*args)
            except Exception as err:
                print(f'{self.name}: {err!r}')
