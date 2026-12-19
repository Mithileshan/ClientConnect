import signal
import time

from .db import engine
from .processing import process

stop = False


def shutdown(*args):
    global stop
    stop = True


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, shutdown)
    while not stop:
        try:
            with engine.begin() as c:
                busy = process(c)
            if not busy:
                time.sleep(0.1)
        except Exception as e:
            print("worker rollback", type(e).__name__, flush=True)
            time.sleep(1)
