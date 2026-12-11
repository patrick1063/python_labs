
import mmap
import multiprocessing as mp
import os
import sys


_DATA = None


def parse_chunk(bounds):
    start, end = bounds
    data = _DATA

    data.seek(start)
    remaining = end - start

    stats = {}
    get = stats.get

    while remaining > 0:
        line = data.readline()
        if not line:
            break

        remaining -= len(line)

        sep = line.find(b";")
        station = line[:sep]
        temperature = int(line[sep + 1:].replace(b".", b""))

        record = get(station)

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
        (cuts[i], cuts[i + 1])
        for i in range(len(cuts) - 1)
        if cuts[i] < cuts[i + 1]
    ]


def merge_stats(parts):
    result = {}
    get = result.get

    for part in parts:
        for station, record in part.items():
            current = get(station)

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
    global _DATA

    workers = min(4, os.cpu_count() or 1)
    jobs = make_ranges(path, workers)

    if not jobs:
        return {}

    with open(path, "rb") as f:
        _DATA = mmap.mmap(
            f.fileno(),
            0,
            access=mmap.ACCESS_READ
        )

    try:
        if len(jobs) == 1:
            return parse_chunk(jobs[0])

        ctx = mp.get_context("fork")

        with ctx.Pool(processes=len(jobs)) as pool:
            return merge_stats(
                pool.imap_unordered(
                    parse_chunk,
                    jobs,
                    chunksize=1
                )
            )

    finally:
        _DATA.close()
        _DATA = None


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
    except OSError as e:
        print(f"error: {e}", file=sys.stderr)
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
