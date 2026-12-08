'''
EValuator: background jobs for visualise gui, keeps tomogram loads and slice renders off the Qt thread
'''

# Import external dependencies
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from typing import Any
from PySide6.QtCore import QObject, Signal

# Jobs: run work on worker threads, results come back to the Qt thread as done or failed signals
class Jobs(QObject):
    # done: token and result of a finished job
    done = Signal(object, object)
    # failed: token and error message of a job that raised
    failed = Signal(object, str)

    # __init__: one worker per kind, so a long load never queues behind slice renders
    def __init__(self) -> None:
        super().__init__()
        self.load_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='visualise-load')
        self.render_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='visualise-render')

    # submit: queue fn on pool, the token comes back with its result or error
    def submit(self, pool: ThreadPoolExecutor, token: object, fn: Callable[[], Any]) -> Future:
        future = pool.submit(fn)
        future.add_done_callback(lambda f: self._finish(token, f))
        return future

    # shutdown: drop queued jobs, let a running one finish
    def shutdown(self) -> None:
        for pool in (self.load_pool, self.render_pool):
            pool.shutdown(wait=False, cancel_futures=True)

    # _finish: runs on the worker thread, Qt delivers the signal to the window's thread
    def _finish(self, token: object, future: Future) -> None:
        if future.cancelled():
            return
        error = future.exception()
        if error is None:
            self.done.emit(token, future.result())
        else:
            self.failed.emit(token, str(error))
