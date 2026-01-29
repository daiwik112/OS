import os
from typing import Optional

class CgroupController:
    """Safe writer for cgroup v2 limits. Provides dry-run mode.

    Important: Must run as root to actually write to `/sys/fs/cgroup`.
    """
    def __init__(self, dry_run: bool = True):
        self.dry_run = dry_run

    def _write_atomic(self, target_path: str, value: str) -> bool:
        if self.dry_run:
            print(f"[dry-run] would write to {target_path}: {value}")
            return True
        temp = target_path + '.tmp'
        try:
            with open(temp, 'w') as f:
                f.write(value)
            os.replace(temp, target_path)
            return True
        except Exception as e:
            print(f"Error writing {target_path}: {e}")
            try:
                if os.path.exists(temp):
                    os.remove(temp)
            except Exception:
                pass
            return False

    def set_cpu_max(self, cgroup_path: str, quota: Optional[int], period: int = 100000) -> bool:
        """Set `cpu.max`. If quota is None, writes `max` to remove limit.

        `quota` is in microseconds. `period` defaults to 100000us (100ms) commonly used.
        """
        target = os.path.join('/sys/fs/cgroup', cgroup_path, 'cpu.max')
        if quota is None:
            value = 'max'
        else:
            # avoid setting to zero
            quota = max(1, int(quota))
            value = f"{quota} {period}"
        return self._write_atomic(target, value)

    def set_memory_max(self, cgroup_path: str, bytes_limit: Optional[int]) -> bool:
        """Set `memory.max`. If `bytes_limit` is None, write `max`."""
        target = os.path.join('/sys/fs/cgroup', cgroup_path, 'memory.max')
        if bytes_limit is None:
            value = 'max'
        else:
            bytes_limit = max(1, int(bytes_limit))
            value = str(bytes_limit)
        return self._write_atomic(target, value)
