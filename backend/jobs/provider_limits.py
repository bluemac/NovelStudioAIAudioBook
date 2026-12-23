"""Cross-process local provider slots and request-start spacing.

All application processes sharing a studio volume must use the same limits.
Locks are local-filesystem advisory locks, not a distributed rate limiter.
"""
from contextlib import contextmanager
from pathlib import Path
import os
import math
import re
import time
from ..database.db import ROOT
from .single_worker import exclusive_worker, WorkerAlreadyRunning


def settings(category):
    if not re.fullmatch(r'[a-z_]{1,32}',category): raise ValueError('Invalid provider category')
    prefix='NOVELSTUDIO_'+category.upper()
    try:
        concurrency=int(os.environ.get(prefix+'_CONCURRENCY','1'))
        interval=float(os.environ.get(prefix+'_INTERVAL_SECONDS','0'))
    except ValueError as exc: raise ValueError('Invalid provider rate limit configuration') from exc
    if not 1<=concurrency<=4 or not 0<=interval<=60: raise ValueError('Provider concurrency must be 1–4 and interval 0–60 seconds')
    return concurrency,interval

@contextmanager
def provider_slot(category, check_cancel=lambda:None):
    limit, interval=settings(category)
    root=ROOT/'.provider-limits'/category
    manager=None
    try:
        while manager is None:
            check_cancel()
            for index in range(limit):
                candidate=exclusive_worker(root/f'slot-{index}')
                try: candidate.__enter__()
                except WorkerAlreadyRunning: continue
                manager=candidate;break
            if manager is None: time.sleep(.2)
        while True:
            check_cancel()
            try:
                with exclusive_worker(root/'clock'):
                    now=time.monotonic();stamp=root/'next-start'
                    try: next_start=float(stamp.read_text())
                    except (OSError,ValueError): next_start=0
                    # A previous boot may have had a larger monotonic epoch.
                    if not math.isfinite(next_start) or next_start>now+60: next_start=0
                    if now>=next_start:
                        stamp.write_text(str(now+interval));break
                    delay=next_start-now
            except WorkerAlreadyRunning:
                delay=.05
            time.sleep(min(delay,.2))
        check_cancel();yield
    finally:
        if manager is not None: manager.__exit__(None,None,None)
