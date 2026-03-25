#!/usr/bin/env python3
import json
import os
import re
import subprocess
import time
from pathlib import Path

PSEUDO_FS_TYPES = {
    "proc",
    "sysfs",
    "devtmpfs",
    "devpts",
    "tmpfs",
    "cgroup",
    "cgroup2",
    "overlay",
    "squashfs",
    "nsfs",
    "mqueue",
    "tracefs",
    "debugfs",
    "securityfs",
    "configfs",
    "fusectl",
    "pstore",
    "autofs",
    "binfmt_misc",
    "rpc_pipefs",
}


def read_text(path):
    return Path(path).read_text(encoding="utf-8", errors="ignore")


def safe_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def safe_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def bytes_to_gib(value):
    if value is None:
        return None
    return round(value / (1024 ** 3), 2)


def run_command(command, timeout=6):
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=timeout,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return None

    if completed.returncode != 0:
        return None
    return completed.stdout.strip()


def read_proc_stat(proc_root):
    first = read_text(Path(proc_root) / "stat").splitlines()[0].split()
    values = list(map(int, first[1:]))
    idle = values[3] + values[4]
    total = sum(values)
    return idle, total


def read_proc_uptime(proc_root):
    uptime_raw = read_text(Path(proc_root) / "uptime").split()
    if not uptime_raw:
        return 0.0
    return safe_float(uptime_raw[0]) or 0.0


def collect_cpu(proc_root):
    idle_a, total_a = read_proc_stat(proc_root)
    time.sleep(0.2)
    idle_b, total_b = read_proc_stat(proc_root)
    idle_delta = idle_b - idle_a
    total_delta = total_b - total_a
    usage_percent = 0.0
    if total_delta > 0:
        usage_percent = round(100.0 * (1 - (idle_delta / total_delta)), 2)

    loadavg_raw = read_text(Path(proc_root) / "loadavg").split()
    loadavg = [safe_float(value) for value in loadavg_raw[:3]]

    cpuinfo = read_text(Path(proc_root) / "cpuinfo")
    model_match = re.search(r"model name\s*:\s*(.+)", cpuinfo)
    cpu_count = len(re.findall(r"^processor\s*:", cpuinfo, flags=re.MULTILINE))

    return {
        "usage_percent": usage_percent,
        "load_avg": loadavg,
        "logical_cores": cpu_count,
        "model_name": model_match.group(1).strip() if model_match else None,
    }


def parse_meminfo(proc_root):
    data = {}
    for line in read_text(Path(proc_root) / "meminfo").splitlines():
        if ":" not in line:
            continue
        key, raw_value = line.split(":", 1)
        parts = raw_value.strip().split()
        value_kb = safe_int(parts[0])
        if value_kb is not None:
            data[key] = value_kb * 1024
    return data


def collect_memory(proc_root):
    meminfo = parse_meminfo(proc_root)
    total = meminfo.get("MemTotal", 0)
    available = meminfo.get("MemAvailable", 0)
    used = max(total - available, 0)
    swap_total = meminfo.get("SwapTotal", 0)
    swap_free = meminfo.get("SwapFree", 0)
    swap_used = max(swap_total - swap_free, 0)

    return {
        "total_bytes": total,
        "used_bytes": used,
        "available_bytes": available,
        "usage_percent": round((used / total) * 100, 2) if total else 0.0,
        "swap_total_bytes": swap_total,
        "swap_used_bytes": swap_used,
        "swap_usage_percent": round((swap_used / swap_total) * 100, 2) if swap_total else 0.0,
    }


def collect_network(proc_root):
    interfaces = []
    total_rx = 0
    total_tx = 0

    lines = read_text(Path(proc_root) / "net" / "dev").splitlines()[2:]
    for line in lines:
        if ":" not in line:
            continue
        name, metrics = line.split(":", 1)
        name = name.strip()
        fields = metrics.split()
        rx_bytes = safe_int(fields[0]) or 0
        tx_bytes = safe_int(fields[8]) or 0
        total_rx += rx_bytes
        total_tx += tx_bytes
        interfaces.append(
            {
                "name": name,
                "rx_bytes": rx_bytes,
                "tx_bytes": tx_bytes,
            }
        )

    return {
        "interfaces": interfaces,
        "totals": {
            "rx_bytes": total_rx,
            "tx_bytes": total_tx,
        },
    }


def normalize_mount_path(host_root, mountpoint):
    if mountpoint == "/":
        return host_root
    return os.path.join(host_root, mountpoint.lstrip("/"))


def collect_storage(proc_root, host_root):
    filesystems = []
    seen_mounts = set()
    mounts_path = Path(proc_root) / "1" / "mounts"
    if not mounts_path.exists():
        mounts_path = Path(proc_root) / "mounts"

    for line in read_text(mounts_path).splitlines():
        parts = line.split()
        if len(parts) < 3:
            continue
        device, mountpoint, fstype = parts[0], parts[1], parts[2]
        if fstype in PSEUDO_FS_TYPES or mountpoint in seen_mounts:
            continue
        seen_mounts.add(mountpoint)

        resolved_path = normalize_mount_path(host_root, mountpoint)
        if not os.path.exists(resolved_path) or not os.path.isdir(resolved_path):
            continue

        try:
            stat = os.statvfs(resolved_path)
        except OSError:
            continue

        total = stat.f_blocks * stat.f_frsize
        available = stat.f_bavail * stat.f_frsize
        used = max(total - (stat.f_bfree * stat.f_frsize), 0)
        filesystems.append(
            {
                "device": device,
                "mountpoint": mountpoint,
                "filesystem": fstype,
                "total_bytes": total,
                "used_bytes": used,
                "available_bytes": available,
                "usage_percent": round((used / total) * 100, 2) if total else 0.0,
            }
        )

    filesystems.sort(key=lambda item: item["mountpoint"])
    return {"filesystems": filesystems}


def categorize_temperature(source_name, label_name):
    text = f"{source_name} {label_name}".lower()
    if any(token in text for token in ("gpu", "vga", "nvidia", "amdgpu")):
        return "gpu"
    if any(token in text for token in ("package id", "tdie", "tctl", "core", "cpu", "k10temp", "zenpower", "tccd")):
        return "cpu"
    if any(token in text for token in ("pch", "systin", "motherboard", "mb", "chipset")):
        return "motherboard"
    if any(token in text for token in ("ambient", "chassis", "case", "system", "acpi")):
        return "chassis"
    return "other"


def friendly_source_name(chip_name):
    chip = chip_name.lower()
    if "k10temp" in chip or "zenpower" in chip:
        return "CPU AMD"
    if "coretemp" in chip:
        return "CPU Intel"
    if "amdgpu" in chip:
        return "GPU AMD"
    if "nvidia" in chip:
        return "GPU NVIDIA"
    if "acpitz" in chip:
        return "Sensores ACPI"
    if "nvme" in chip:
        return "SSD NVMe"
    cleaned = re.sub(r"-pci-[0-9a-f]+", "", chip_name, flags=re.IGNORECASE)
    cleaned = cleaned.replace("_", " ").strip()
    return cleaned or chip_name


def friendly_temperature_label(chip_name, label_name):
    raw = (label_name or "").strip()
    lowered = raw.lower()
    chip = chip_name.lower()

    ccd_match = re.fullmatch(r"tccd(\d+)", lowered)
    if ccd_match:
        return f"CPU CCD {int(ccd_match.group(1))}"

    mapping = {
        "tctl": "Controle da CPU",
        "tdie": "Die da CPU",
        "package id 0": "Pacote da CPU",
        "edge": "Borda da GPU",
        "junction": "JunÃ§Ã£o da GPU",
        "mem": "MemÃ³ria da GPU",
        "composite": "Temperatura composta",
        "sensor 1": "Sensor 1",
        "sensor 2": "Sensor 2",
        "systin": "Sistema",
        "cputin": "CPU",
        "auxtin": "Auxiliar",
    }
    if lowered in mapping:
        return mapping[lowered]

    if lowered.startswith("core "):
        return raw.replace("Core", "NÃºcleo")

    if lowered == "temp1":
        if "k10temp" in chip or "coretemp" in chip:
            return "CPU"
        if "amdgpu" in chip or "nvidia" in chip:
            return "GPU"
        return "Sensor 1"
    if lowered == "temp2":
        return "Sensor 2"
    if lowered == "temp3":
        return "Sensor 3"

    return raw or "Sensor"


def collect_temperatures():
    output = run_command(["sensors", "-j"])
    categories = {"cpu": [], "motherboard": [], "gpu": [], "chassis": [], "other": []}
    if not output:
        return categories

    try:
        data = json.loads(output)
    except json.JSONDecodeError:
        return categories

    for chip_name, chip_payload in data.items():
        if not isinstance(chip_payload, dict):
            continue
        for sensor_name, sensor_payload in chip_payload.items():
            if not isinstance(sensor_payload, dict):
                continue
            for key, value in sensor_payload.items():
                if not key.endswith("_input"):
                    continue
                temp_c = safe_float(value)
                if temp_c is None:
                    continue
                raw_label = sensor_payload.get("label") or sensor_name
                category = categorize_temperature(chip_name, raw_label)
                categories[category].append(
                    {
                        "chip": chip_name,
                        "chip_display": friendly_source_name(chip_name),
                        "label": raw_label,
                        "display_label": friendly_temperature_label(chip_name, raw_label),
                        "temp_c": round(temp_c, 2),
                    }
                )

    for values in categories.values():
        values.sort(key=lambda item: (item["chip_display"], item["display_label"]))
    return categories


def collect_gpu():
    output = run_command(
        [
            "nvidia-smi",
            "--query-gpu=name,utilization.gpu,memory.total,memory.used,temperature.gpu,power.draw",
            "--format=csv,noheader,nounits",
        ]
    )
    gpus = []
    if not output:
        return gpus

    for line in output.splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) < 6:
            continue
        gpus.append(
            {
                "name": parts[0],
                "utilization_percent": safe_float(parts[1]),
                "memory_total_mb": safe_int(parts[2]),
                "memory_used_mb": safe_int(parts[3]),
                "temperature_c": safe_float(parts[4]),
                "power_w": safe_float(parts[5]),
            }
        )
    return gpus


def collect_gpu_process_usage():
    output = run_command(
        [
            "nvidia-smi",
            "--query-compute-apps=pid,used_gpu_memory",
            "--format=csv,noheader,nounits",
        ]
    )
    usage_by_pid = {}
    if not output:
        return usage_by_pid

    for line in output.splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) < 2:
            continue
        pid = safe_int(parts[0])
        used_gpu_memory_mb = safe_int(parts[1])
        if pid is None:
            continue
        entry = usage_by_pid.setdefault(pid, {"gpu_memory_mb": 0})
        entry["gpu_memory_mb"] += used_gpu_memory_mb or 0
    return usage_by_pid


def parse_process_stat(stat_line):
    line = stat_line.strip()
    left = line.find("(")
    right = line.rfind(")")
    if left <= 0 or right <= left:
        return None

    pid = safe_int(line[:left].strip())
    command = line[left + 1:right]
    fields = line[right + 2 :].split()
    if pid is None or len(fields) < 22:
        return None

    cpu_ticks = (safe_int(fields[11]) or 0) + (safe_int(fields[12]) or 0)
    rss_pages = safe_int(fields[21]) or 0
    return {
        "pid": pid,
        "name": command,
        "cpu_ticks": cpu_ticks,
        "rss_pages": rss_pages,
    }


def read_process_name(proc_pid_dir, fallback_name):
    cmdline_path = proc_pid_dir / "cmdline"
    try:
        raw = cmdline_path.read_bytes().replace(b"\x00", b" ").strip()
    except OSError:
        raw = b""
    if raw:
        return raw.decode("utf-8", errors="ignore")
    return fallback_name


def sample_processes(proc_root):
    processes = {}
    proc_path = Path(proc_root)
    for proc_pid_dir in proc_path.iterdir():
        if not proc_pid_dir.is_dir() or not proc_pid_dir.name.isdigit():
            continue
        try:
            stat_line = read_text(proc_pid_dir / "stat")
        except OSError:
            continue

        parsed = parse_process_stat(stat_line)
        if not parsed:
            continue

        parsed["name"] = read_process_name(proc_pid_dir, parsed["name"])
        processes[parsed["pid"]] = parsed
    return processes


def collect_processes(proc_root, limit=60):
    clock_ticks = os.sysconf(os.sysconf_names["SC_CLK_TCK"])
    page_size = os.sysconf("SC_PAGE_SIZE")
    first_sample = sample_processes(proc_root)
    first_uptime = read_proc_uptime(proc_root)
    time.sleep(0.2)
    second_sample = sample_processes(proc_root)
    second_uptime = read_proc_uptime(proc_root)
    uptime_delta = max(second_uptime - first_uptime, 0.2)

    gpu_usage = collect_gpu_process_usage()
    processes = []

    for pid, current in second_sample.items():
        previous = first_sample.get(pid)
        previous_ticks = previous["cpu_ticks"] if previous else current["cpu_ticks"]
        cpu_delta = max(current["cpu_ticks"] - previous_ticks, 0)
        cpu_percent = (cpu_delta / clock_ticks) / uptime_delta * 100.0
        gpu_memory_mb = gpu_usage.get(pid, {}).get("gpu_memory_mb", 0)

        processes.append(
            {
                "pid": pid,
                "name": current["name"],
                "cpu_percent": round(cpu_percent, 2),
                "memory_bytes": current["rss_pages"] * page_size,
                "gpu_memory_mb": gpu_memory_mb,
            }
        )

    processes.sort(
        key=lambda item: (
            item["cpu_percent"],
            item["memory_bytes"],
            item["gpu_memory_mb"],
        ),
        reverse=True,
    )
    return processes[:limit]


def collect_all(proc_root="/proc", host_root="/"):
    temperatures = collect_temperatures()
    snapshot = {
        "cpu": collect_cpu(proc_root),
        "memory": collect_memory(proc_root),
        "network": collect_network(proc_root),
        "storage": collect_storage(proc_root, host_root),
        "gpu": collect_gpu(),
        "temperatures": temperatures,
        "processes": collect_processes(proc_root),
    }
    cpu_temps = [item["temp_c"] for item in temperatures["cpu"] if item.get("temp_c") is not None]
    snapshot["cpu"]["temperature_c"] = max(cpu_temps) if cpu_temps else None
    return snapshot


def build_summary(snapshot):
    memory = snapshot["memory"]
    return {
        "cpu_usage_percent": snapshot["cpu"]["usage_percent"],
        "cpu_temperature_c": snapshot["cpu"].get("temperature_c"),
        "memory_usage_percent": memory["usage_percent"],
        "memory_used_gib": bytes_to_gib(memory["used_bytes"]),
        "memory_total_gib": bytes_to_gib(memory["total_bytes"]),
    }


