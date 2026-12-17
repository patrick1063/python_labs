import mmap
import multiprocessing as mp
import os
import sys


def parse_chunk(args):
    path, start, end = args
    stats = {}

    with open(path, "rb") as f:
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
            data.seek(start)
            remaining = end - start

            while remaining > 0:
                line = data.readline()
                if not line:
                    break

                remaining -= len(line)

                sep = line.find(b";")
                station = line[:sep]
                temperature = int(
                    line[sep + 1:].replace(b".", b"")
                )

                record = stats.get(station)

                if record is None:
                    stats[station] = [
                        temperature,
                        temperature,
                        temperature,
                        1
                    ]
                else:
                    if temperature < record[0]:
                        record[0] = temperature
                    elif temperature > record[1]:
                        record[1] = temperature

                    record[2] += temperature
                    record[3] += 1

    return stats


def make_ranges(path, workers):
    size = os.path.getsize(path)

    if size == 0:
        return []

    cuts = [0]

    with open(path, "rb") as f:
        for i in range(1, workers):
            f.seek(size * i // workers)
            f.readline()
            cuts.append(f.tell())

    cuts.append(size)

    return [
        (path, cuts[i], cuts[i + 1])
        for i in range(len(cuts) - 1)
        if cuts[i] < cuts[i + 1]
    ]


def merge_stats(parts):
    result = {}

    for part in parts:
        for station, record in part.items():
            current = result.get(station)

            if current is None:
                result[station] = record
            else:
                if record[0] < current[0]:
                    current[0] = record[0]

                if record[1] > current[1]:
                    current[1] = record[1]

                current[2] += record[2]
                current[3] += record[3]

        part.clear()

    return result


def collect_stats(path):
    cpu_count = getattr(os, "process_cpu_count", os.cpu_count)() or 1
    workers = min(4, cpu_count)

    jobs = make_ranges(path, workers)

    if not jobs:
        return {}

    if len(jobs) == 1:
        return parse_chunk(jobs[0])

    method = "fork" if "fork" in mp.get_all_start_methods() else "spawn"
    context = mp.get_context(method)

    with context.Pool(processes=len(jobs)) as pool:
        return merge_stats(
            pool.imap(parse_chunk, jobs, chunksize=1)
        )


def format_tenths(value):
    if value < 0:
        value = -value
        return f"-{value // 10}.{value % 10}"

    return f"{value // 10}.{value % 10}"


def main():
    if len(sys.argv) != 2:
        print("usage: main.py <file>", file=sys.stderr)
        return 1

    try:
        stats = collect_stats(sys.argv[1])
    except OSError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    write = sys.stdout.write

    for station in sorted(stats):
        min_temp, max_temp, total, count = stats[station]

        mean = (2 * total + count) // (2 * count)

        write(
            f"{station.decode('utf-8')};"
            f"{format_tenths(min_temp)};"
            f"{format_tenths(mean)};"
            f"{format_tenths(max_temp)}\n"
        )

    return 0


if __name__ == "__main__":
    raise SystemExit(main())