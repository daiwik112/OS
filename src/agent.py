import time
import logging
import argparse
import os
from src.monitor import CgroupMonitor
from src.controller import CgroupController
from src.predictor import MovingAveragePredictor


def find_cgroup_path_for_container(container_id: str):
    """Heuristic mapping from a container id to a likely cgroup path under /sys/fs/cgroup.

    This tries a few common layouts and returns the first path that exists. It is conservative
    and intended for prototyping — for production use integrate with the container runtime.
    """
    candidates = [
        os.path.join('docker', container_id),
        container_id,
        f"system.slice/docker-{container_id}.scope",
        f"system.slice/containerd-{container_id}.scope",
    ]
    for c in candidates:
        full = os.path.join('/sys/fs/cgroup', c)
        if os.path.exists(full):
            return c
    return None


def run_iteration(cgroup_paths, monitor, controller, predictors, histories, threshold=2000000):
    """Run a single sampling/predict/apply iteration for the given cgroup paths."""
    for p in cgroup_paths:
        sample = monitor.sample(p)
        cpu = sample['cpu_stat'].get('usage_usec', 0) if sample['cpu_stat'] else 0
        mem = sample['memory_bytes'] or 0
        histories[p].append(cpu)
        if len(histories[p]) > 1000:
            histories[p].pop(0)

        predictors[p].fit(histories[p])
        pred_cpu = predictors[p].predict()

        if pred_cpu > threshold:
            new_quota = int(pred_cpu * 1.2)
            logging.info("Predicted cpu for %s: %s -> set cpu.max %s", p, pred_cpu, new_quota)
            controller.set_cpu_max(p, new_quota)
        else:
            controller.set_cpu_max(p, None)


def main_loop(cgroup_paths, interval=5, dry_run=True, log_level=logging.INFO):
    logging.basicConfig(level=log_level, format='[%(levelname)s] %(message)s')
    monitor = CgroupMonitor()
    controller = CgroupController(dry_run=dry_run)
    predictors = {p: MovingAveragePredictor(window=5) for p in cgroup_paths}
    histories = {p: [] for p in cgroup_paths}

    try:
        while True:
            run_iteration(cgroup_paths, monitor, controller, predictors, histories)
            time.sleep(interval)
    except KeyboardInterrupt:
        logging.info('Exiting agent loop')


def parse_args(argv=None):
    p = argparse.ArgumentParser(description='Smart OS-level container agent (prototype)')
    p.add_argument('paths', nargs='*', help='cgroup paths (relative to /sys/fs/cgroup) or container IDs')
    p.add_argument('--interval', type=int, default=5, help='Sampling interval in seconds')
    p.add_argument('--dry-run', action='store_true', help='Do not write to cgroup files, only log')
    p.add_argument('--docker-ids', action='store_true', help='Treat provided paths as Docker container IDs and try mapping')
    p.add_argument('--log-level', default='INFO', help='Logging level')
    return p.parse_args(argv)


def run_from_cli(argv=None):
    args = parse_args(argv)
    # Default path if none provided
    if not args.paths:
        cgroup_paths = ['.']
    else:
        cgroup_paths = []
        for p in args.paths:
            if args.docker_ids:
                mapped = find_cgroup_path_for_container(p)
                if mapped:
                    cgroup_paths.append(mapped)
                else:
                    logging.warning('Could not map container %s to cgroup path; using literal value', p)
                    cgroup_paths.append(p)
            else:
                cgroup_paths.append(p)

    main_loop(cgroup_paths, interval=args.interval, dry_run=args.dry_run, log_level=getattr(logging, args.log_level.upper(), logging.INFO))


if __name__ == '__main__':
    run_from_cli()
