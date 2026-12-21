"""YouTube simulado para las pruebas de los vídeos. Imita la forma de las respuestas reales (tests/videos_fixtures.json)."""
import json, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

KEY = "AIzaPRUEBA_0123456789-abcdefghijklmnopq"


class FakeYouTube:
    """channels: {id: {title, handle, lists: {'UULF': [ids], …}, playlists: [(id, título, [ids])]}}; videos: {id: dict}."""

    def __init__(self):
        self.channels, self.videos = {}, {}
        self.calls, self.urls, self.keys = 0, [], set()
        self.fail, self.quota_after, self.hidden_ok = 0, None, True
        me = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def out(self, code, obj):
                b = json.dumps(obj).encode()
                self.send_response(code); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

            def do_GET(self):
                u = urlparse(self.path)
                self.out(*me.answer(u.path.strip("/"), {k: v[0] for k, v in parse_qs(u.query).items()}, self))
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_port}/"

    def add_channel(self, cid, title, handle, video=(), short=(), live=(), members=(), playlists=(), **durs):
        self.channels[cid] = {"title": title, "handle": handle, "lists": {"UULF": list(video), "UUSH": list(short), "UULV": list(live), "UUMO": list(members)},
                              "playlists": list(playlists)}
        for k, ids, d in (("v", video, "PT30M"), ("s", short, "PT50S"), ("l", live, "PT4H"), ("m", members, "PT20M")):
            for n, i in enumerate(ids):
                self.videos.setdefault(i, {"channel": cid, "title": f"{title} {i}", "dur": durs.get(i, d), "live": k == "l",
                                           "pub": f"2026-{12 - n // 28 % 12:02d}-{28 - n % 28:02d}T10:00:00Z"})

    def video(self, i):
        v = self.videos[i]
        d = {"id": i, "snippet": {"title": v["title"], "channelId": v["channel"], "channelTitle": (self.channels.get(v["channel"]) or {"title": "Otro canal"})["title"],
                                  "publishedAt": v["pub"], "liveBroadcastContent": v.get("lbc", "none"), "localized": {"title": "TRADUCIDO"}},
             "contentDetails": {"duration": v["dur"]}, "status": {"embeddable": v.get("embed", True), "privacyStatus": "public"}}
        if v["live"]:
            d["liveStreamingDetails"] = {"actualEndTime": "2026-01-01T00:00:00Z"}
        return d

    def answer(self, res, q, h):
        self.calls += 1; self.urls.append(h.path); self.keys.add(h.headers.get("X-Goog-Api-Key"))
        err = lambda c, r: (c, {"error": {"code": c, "message": "mensaje " + r, "errors": [{"reason": r}]}})  # noqa: E731
        if self.fail:
            self.fail -= 1
            return err(503, "backendError")
        if self.quota_after is not None and self.calls > self.quota_after:
            return err(403, "quotaExceeded")
        if h.headers.get("X-Goog-Api-Key") != KEY:
            return err(400, "badRequest")
        if res == "channels":
            hit = [c for c, d in self.channels.items() if c == q.get("id") or d["handle"].lower() == q.get("forHandle", "").lower()]
            return 200, {"items": [{"id": c, "snippet": {"title": self.channels[c]["title"], "customUrl": self.channels[c]["handle"],
                                                         "thumbnails": {"medium": {"url": "https://x/" + c}}},
                                    "contentDetails": {"relatedPlaylists": {"uploads": "UU" + c[2:]}}} for c in hit]} if hit else {}
        if res == "playlists":
            if "id" in q:
                return 200, {"items": [{"id": p[0], "snippet": {"title": p[1], "channelId": c, "channelTitle": d["title"]}}
                                       for c, d in self.channels.items() for p in d["playlists"] if p[0] == q["id"]]}
            return 200, {"items": [{"id": p[0], "snippet": {"title": p[1]}} for p in self.channels[q["channelId"]]["playlists"]]}
        if res == "playlistItems":
            pid, xs = q["playlistId"], None
            for c, d in self.channels.items():
                li = d["lists"]
                if pid == "UU" + c[2:]:
                    xs = li["UULF"] + li["UUSH"] + li["UULV"]
                elif pid[4:] == c[2:] and pid[:4] in li and li[pid[:4]] and self.hidden_ok:
                    xs = li[pid[:4]]
                for p in d["playlists"]:
                    if p[0] == pid:
                        xs = p[2]
            if xs is None:
                return err(404, "playlistNotFound")
            n = int(q.get("pageToken") or 0)
            items = []
            for k, i in enumerate(xs[n:n + 50], n):
                v = self.videos.get(i)
                s = {"title": v["title"] if v else "Private video", "position": k, "resourceId": {"videoId": i}}
                if v:
                    s.update(videoOwnerChannelId=v["channel"], videoOwnerChannelTitle="x")
                items.append({"snippet": s, "contentDetails": {"videoId": i}})
            return 200, dict({"items": items}, **({"nextPageToken": str(n + 50)} if n + 50 < len(xs) else {}))
        if res == "videos":
            ids = q["id"].split(",")
            return err(400, "tooMany") if len(ids) > 50 else (200, {"items": [self.video(i) for i in ids if i in self.videos]})
        return err(404, "x")
