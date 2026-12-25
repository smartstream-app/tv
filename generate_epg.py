import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
import gzip
import json
import logging
import os
from pathlib import Path
import time
import xml.etree.ElementTree as ET

import guide

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("generate_epg")


def _prune_old_programmes(xml_strings, min_stop_ymd):
    """Keep cached programmes whose stop date (YYYYMMDD) is >= min_stop_ymd."""
    kept = []
    for s in xml_strings:
        try:
            el = ET.fromstring(s)
            stop_attr = el.attrib.get("stop", "")
            if len(stop_attr) >= 8 and stop_attr[:8] < min_stop_ymd:
                continue
            kept.append(s)
        except Exception:
            continue
    return kept


def _cache_file(cache_dir: Path, xmltv_id: str) -> Path:
    safe = "".join(c if (c.isalnum() or c in "._-") else "_" for c in xmltv_id)
    return cache_dir / f"{safe}.json"


def _load_cached_channel(cache_dir: Path, xmltv_id: str, min_stop_ymd: str):
    path = _cache_file(cache_dir, xmltv_id)
    if not path.exists():
        return [], 0, None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        progs = _prune_old_programmes(data.get("programmes") or [], min_stop_ymd)
        consecutive_failures = int(data.get("consecutive_failures") or 0)
        last_ok = data.get("last_success_utc")
        return progs, consecutive_failures, last_ok
    except Exception as e:
        log.warning("Could not read cache for %s: %s", xmltv_id, e)
        return [], 0, None


def _save_cached_channel(cache_dir: Path, xmltv_id: str, programmes, consecutive_failures: int, last_ok_utc):
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = _cache_file(cache_dir, xmltv_id)
    payload = {
        "xmltv_id": xmltv_id,
        "last_success_utc": last_ok_utc,
        "consecutive_failures": consecutive_failures,
        "programme_count": len(programmes),
        "programmes": programmes,
    }
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _fetch_one(ch, cache_dir: Path, min_stop_ymd: str):
    xid = ch["xmltv_id"]
    name = ch["name"]
    t0 = time.perf_counter()
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        xml_progs = guide.fetch_channel(ch, retries=2)
        if not xml_progs:
            raise RuntimeError("0 programmes returned")
        dt = time.perf_counter() - t0
        _save_cached_channel(cache_dir, xid, xml_progs, 0, now_utc)
        parsed_dates = sorted({ET.fromstring(p).attrib.get("start", "")[:8] for p in xml_progs})
        days_covered = len([d for d in parsed_dates if d])
        log.info("OK   %-28s (%s) -> %4d progs, %2d days in %.1fs", name, xid, len(xml_progs), days_covered, dt)
        return {
            "name": name,
            "xmltv_id": xid,
            "type": ch.get("type"),
            "ok": True,
            "programmes": xml_progs,
            "count": len(xml_progs),
            "days": days_covered,
            "duration_sec": round(dt, 2),
            "used_cache": False,
            "error": None,
            "consecutive_failures": 0,
        }
    except Exception as e:
        dt = time.perf_counter() - t0
        cached_progs, prev_fails, last_ok = _load_cached_channel(cache_dir, xid, min_stop_ymd)
        fails = prev_fails + 1
        _save_cached_channel(cache_dir, xid, cached_progs, fails, last_ok)
        log.error(
            "FAIL %-28s (%s) -> %s (cached fallback: %d progs, fail #%d)",
            name, xid, e, len(cached_progs), fails,
        )
        return {
            "name": name,
            "xmltv_id": xid,
            "type": ch.get("type"),
            "ok": False,
            "programmes": cached_progs,
            "count": len(cached_progs),
            "days": 0,
            "duration_sec": round(dt, 2),
            "used_cache": len(cached_progs) > 0,
            "last_success_utc": last_ok,
            "error": str(e),
            "consecutive_failures": fails,
        }


def main():
    parser = argparse.ArgumentParser(description="Build tiered XMLTV (.xml + .xml.gz) files and health reports.")
    parser.add_argument("--mode", choices=["1_2d", "6_7d", "14_29d"], required=True)
    parser.add_argument("--output", required=True, help="Output .xml file path (.xml.gz is also written alongside it)")
    parser.add_argument("--cache-dir", default=".epg_cache", help="Directory for per-channel fallback cache")
    parser.add_argument("--report-json", default="health_report.json", help="Path to JSON health report")
    parser.add_argument("--report-md", default="health_report.md", help="Path to Markdown health summary")
    parser.add_argument("--workers", type=int, default=3, help="Concurrent channel workers")
    parser.add_argument("--limit-channels", type=int, default=0, help="Optional limit for smoke testing")
    args = parser.parse_args()

    channels = list(guide.CHANNEL_GROUPS[args.mode])
    if args.limit_channels and args.limit_channels > 0:
        channels = channels[: args.limit_channels]

    cache_dir = Path(args.cache_dir)
    min_stop_ymd = (datetime.now(timezone.utc) - timedelta(days=1)).strftime("%Y%m%d")

    t_start = time.perf_counter()
    results_by_id = {}

    # Pre-warm Allente cache on a single thread first so parallel workers reuse it with 0 extra HTTP requests
    allente_channels = [c for c in channels if c.get("type") == "allente"]
    other_channels = [c for c in channels if c.get("type") != "allente"]

    if allente_channels:
        first_allente = allente_channels[0]
        results_by_id[first_allente["xmltv_id"]] = _fetch_one(first_allente, cache_dir, min_stop_ymd)
        remaining = allente_channels[1:] + other_channels
    else:
        remaining = other_channels

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futs = {pool.submit(_fetch_one, ch, cache_dir, min_stop_ymd): ch for ch in remaining}
        for fut in as_completed(futs):
            res = fut.result()
            results_by_id[res["xmltv_id"]] = res

    ordered_results = [results_by_id[ch["xmltv_id"]] for ch in channels]
    progs_by_channel = {r["xmltv_id"]: r["programmes"] for r in ordered_results}
    xml_bytes = guide.build_xmltv(
        progs_by_channel,
        channels=channels,
        generator_name=f"XMLTV-Extractor-DK-{args.mode}-v3.1",
    )
    gz_bytes = gzip.compress(xml_bytes, compresslevel=9, mtime=0)

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = out_path.with_suffix(out_path.suffix + ".tmp")
    tmp_out.write_bytes(xml_bytes)
    os.replace(tmp_out, out_path)

    gz_path = Path(str(out_path) + ".gz")
    tmp_gz = Path(str(gz_path) + ".tmp")
    tmp_gz.write_bytes(gz_bytes)
    os.replace(tmp_gz, gz_path)

    total_elapsed = round(time.perf_counter() - t_start, 2)
    failed = [r for r in ordered_results if not r["ok"]]
    succeeded = [r for r in ordered_results if r["ok"]]
    total_progs = sum(r["count"] for r in ordered_results)

    generated_utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    report = {
        "mode": args.mode,
        "generated_utc": generated_utc,
        "duration_sec": total_elapsed,
        "output_file": str(out_path),
        "output_bytes": len(xml_bytes),
        "output_gzip_file": str(gz_path),
        "output_gzip_bytes": len(gz_bytes),
        "total_channels": len(ordered_results),
        "ok_channels": len(succeeded),
        "failed_channels_count": len(failed),
        "total_programmes": total_progs,
        "failed_channels": [
            {
                "name": r["name"],
                "xmltv_id": r["xmltv_id"],
                "type": r["type"],
                "error": r["error"],
                "used_cache": r["used_cache"],
                "cached_programmes": r["count"],
                "last_success_utc": r.get("last_success_utc"),
                "consecutive_failures": r["consecutive_failures"],
            }
            for r in failed
        ],
    }

    Path(args.report_json).write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    md_lines = [
        f"## EPG Status (`{args.mode}`) — {generated_utc}",
        f"- **Kanaler OK:** {len(succeeded)} / {len(ordered_results)}",
        f"- **Programmer i alt:** {total_progs}",
        f"- **Ukomprimeret:** {len(xml_bytes) / 1024:.1f} KB (`{out_path.name}`)",
        f"- **Pakket (gzip -9):** {len(gz_bytes) / 1024:.1f} KB (`{gz_path.name}`)",
        f"- **Varighed:** {total_elapsed:.1f} sek.",
    ]
    if failed:
        md_lines.append("")
        md_lines.append(f"### ⚠️ Fejlede kanaler ({len(failed)})")
        for r in failed:
            fallback_note = f"bruger cache ({r['count']} prog.)" if r["used_cache"] else "ingen cache (0 prog.)"
            md_lines.append(
                f"- **{r['name']}** (`{r['xmltv_id']}`, kilde `{r['type']}`, fejl #{r['consecutive_failures']}): "
                f"`{r['error']}` — *{fallback_note}*"
            )
    else:
        md_lines.append("")
        md_lines.append("### ✅ Alle kanaler hentet uden fejl")

    Path(args.report_md).write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    log.info(
        "Finished %s: %d/%d channels OK, %d programmes, raw=%.2f MB, gz=%.2f MB in %.1fs",
        args.mode,
        len(succeeded),
        len(ordered_results),
        total_progs,
        len(xml_bytes) / (1024 * 1024),
        len(gz_bytes) / (1024 * 1024),
        total_elapsed,
    )


if __name__ == "__main__":
    main()
