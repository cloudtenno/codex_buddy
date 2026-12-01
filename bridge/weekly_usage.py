"""Verified account allowance, independent of session health or token counts."""
import asyncio
import math
import time


class WeeklyUsage:
    def __init__(self, clock=time.monotonic, wall_clock=time.time):
        self.clock, self.wall_clock = clock, wall_clock
        self.clear()

    def clear(self):
        self.value = None

    def update(self, result):
        # Codex 0.171 account/rateLimits/read. Only the overall codex bucket;
        # model-specific buckets and short windows must never stand in for it.
        self.clear()
        buckets = result.get("rateLimitsByLimitId")
        bucket = buckets.get("codex") if isinstance(buckets, dict) else result.get("rateLimits")
        if not isinstance(bucket, dict) or bucket.get("limitId", "codex") != "codex":
            return
        windows = [bucket.get(key) for key in ("primary", "secondary")]
        weekly = [w for w in windows if isinstance(w, dict) and w.get("windowDurationMins") == 10080]
        if len(weekly) != 1:
            return
        window = weekly[0]
        used, reset = window.get("usedPercent"), window.get("resetsAt")
        if (type(used) not in (int, float) or not math.isfinite(used) or not 0 <= used <= 100
                or type(reset) is not int or reset <= self.wall_clock()):
            return
        self.value = (100-used, reset, self.clock())

    def snapshot(self):
        if self.value is None:
            return {"available": False}
        remaining, reset, verified = self.value
        age = max(0, self.clock()-verified)
        valid = min(300-age, reset-self.wall_clock())
        if valid <= 0:
            return {"available": False}
        return {"available": True, "remaining_percent": remaining, "reset_at": reset,
                "verified_age_ms": int(age*1000), "valid_for_ms": int(valid*1000)}


async def monitor_usage(manager, socket_path, rpc_factory=None, clock=time.monotonic, sleep=asyncio.sleep):
    from .codex_monitor import Rpc
    rpc_factory = rpc_factory or Rpc
    wake = asyncio.Event()
    last_refresh = float("-inf")
    account_revision = 0

    def notification(message):
        nonlocal account_revision
        method = message.get("method")
        if method == "account/updated":
            account_revision += 1
            manager.weekly_usage.clear()
            wake.set()
        elif method == "account/rateLimits/updated":
            wake.set()  # Sparse notifications trigger a complete read.

    while True:
        try:
            async with rpc_factory(socket_path, notification=notification) as rpc:
                due = clock()
                while True:
                    now = clock()
                    if now >= due or (wake.is_set() and now-last_refresh >= 15):
                        wake.clear()
                        revision = account_revision
                        try:
                            result = await rpc.call("account/rateLimits/read", {"excludeResetCreditDetails": True})
                            # An account change during the query invalidates its response.
                            if revision == account_revision:
                                manager.weekly_usage.update(result)
                        except Exception:
                            pass  # Keep the last verified value for at most five minutes.
                        last_refresh = clock()
                        due = last_refresh+60
                    if rpc.reader.done():
                        raise ConnectionError("Quota observer disconnected")
                    await sleep(.5)
        except asyncio.CancelledError:
            raise
        except Exception:
            await sleep(5)
