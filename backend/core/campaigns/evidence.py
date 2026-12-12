from pydantic import JsonValue


def captions(data: JsonValue) -> list[str]:
    """Only normalized captions, bounded independently of source payload size."""
    if isinstance(data, dict):
        videos = data.get("videos", data.get("references", []))
        if "caption" in data:
            videos = [data]
    else:
        videos = data
    if not isinstance(videos, list):
        return []
    return [
        v["caption"][:1000]
        for v in videos[:30]
        if isinstance(v, dict) and isinstance(v.get("caption"), str) and v["caption"].strip()
    ]
