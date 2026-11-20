"""Resolve filming dates from recording evidence independently of workflow timestamps."""
from datetime import date, datetime
from pathlib import Path

import av

from backend.store import DATA


def camera_date(path):
    try:
        # Read tags only. Container creation_time can describe a later transcode.
        with av.open(str(path), metadata_errors='replace') as container:
            sources = [container.metadata, *(stream.metadata for stream in container.streams.video)]
            dates = set()
            for tags in sources:
                for key, value in tags.items():
                    if key.lower() not in {'com.apple.quicktime.creationdate', 'datetimeoriginal', 'date_time_original'}:
                        continue
                    try:
                        stamp = value.strip()
                        if stamp[4:5] == ':' and stamp[7:8] == ':':
                            stamp = stamp[:10].replace(':', '-') + stamp[10:]
                        dates.add(datetime.fromisoformat(stamp).date().isoformat())
                    except ValueError:
                        continue
            if len(dates) == 1:
                return {'date': dates.pop(), 'source': 'camera'}
    except (OSError, ValueError, av.error.FFmpegError):
        pass
    return None


def shooting_evidence(record):
    if record.get('shooting_date_evidence'):
        return record['shooting_date_evidence']
    evidence = record.get('date_evidence') or {}
    if evidence.get('source') == 'manual' and evidence.get('reference') == 'video_start':
        try:
            day = date.fromisoformat(record['captured_at'][:10])
            return {'date': day.isoformat(), 'source': 'manual'}
        except (ValueError, KeyError, TypeError):
            pass
    if 'shooting_date_evidence' not in record and record.get('video'):
        camera = camera_date(DATA / 'videos' / Path(record['video']).name)
        if camera:
            return camera

    # Transcription stores the original candidates with their text and video offsets.
    # A distinct day is enough even when that day was spoken with different times.
    candidates_by_day = {}
    for candidate in (record.get('speech') or {}).get('candidates', []):
        try:
            day = date.fromisoformat(candidate.get('date', '')).isoformat()
        except (TypeError, ValueError):
            continue
        candidates_by_day.setdefault(day, candidate)
    if len(candidates_by_day) == 1:
        day, candidate = next(iter(candidates_by_day.items()))
        return {'date': day, 'source': 'speech', 'candidate': candidate}
    return None


def shooting_date(record):
    return (shooting_evidence(record) or {}).get('date', '')
