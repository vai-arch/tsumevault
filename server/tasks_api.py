"""TC: control de las tareas automáticas (docs/WORKPLAN_TAREAS.md).

Junta en una sola lista cómo va cada tarea diaria, las del servidor y las de los ordenadores de Victor, para ⚙ → Servidor.
Las del servidor se miran donde ya dejan su resultado. Las de los ordenadores avisan ellas (tools/informe.py) al empezar y
al acabar: POST /tasks/report. Se guardan en tareas.json, aparte de las bases de datos. Solo usa la biblioteca estándar.
"""
import json, os, re, threading
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
LOCK = threading.Lock()
SERVER_DAYS, PC_DAYS = 2, 3        # sin ejecutarse más de estos días: aviso (un fin de semana con el PC apagado no molesta)
HALF_HOURS = 5                     # empezó y no ha acabado: se cortó (Windows corta las tareas a las 4 h)
HEALTH_HOURS = 1                   # el vigilante pasa cada 2 minutos
PC_TASKS = {"diario": "Copias y kifubara", "analisis": "Análisis de partidas", "videos": "Copia de vídeos", "copias": "Solo copias del servidor"}
SOLO_UNO = {"diario"}              # si la hacen dos ordenadores, entre los dos pueden pasar del tope pactado con kifubara
LEVELS = ("ok", "warn", "bad")


def path():
    return os.environ.get("TSUMEVAULT_TASKS") or os.path.join(HERE, "tareas.json")


def health_log():
    return os.environ.get("TSUMEVAULT_HEALTH_LOG") or "/var/log/tsumevault_healthcheck.log"


def health_stamp():
    return os.environ.get("TSUMEVAULT_HEALTH_STAMP") or os.path.join(HERE, "healthcheck.stamp")


def utcnow():
    return datetime.now(timezone.utc)


def iso(t):
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def when(s):
    """Fecha con zona, o None. Sin zona se toma como UTC."""
    try:
        t = datetime.fromisoformat(re.sub(r"([+-]\d\d)(\d\d)$", r"\1:\2", str(s).replace("Z", "+00:00")))
        return t if t.tzinfo else t.replace(tzinfo=timezone.utc)
    except (ValueError, TypeError):
        return None


def load():
    try:
        with open(path(), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) and isinstance(d.get("tasks"), dict) else {"tasks": {}}
    except (OSError, ValueError):
        return {"tasks": {}}


def save(d):
    tmp = path() + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path())


def _txt(v, n):
    return re.sub(r"[^\S\n]+", " ", str(v or "")).strip()[:n]


def report(body, now=None):
    """Aviso de un ordenador. {task, pc, phase: start|end, level, summary, detail, behind}"""
    task, phase, pc = body["task"], body["phase"], _txt(body["pc"], 60)
    if task not in PC_TASKS or phase not in ("start", "end") or not pc:
        raise ValueError("aviso de tarea no válido")
    t = iso(now or utcnow())
    with LOCK:
        d = load()
        r = d["tasks"].setdefault(task, {})
        r.pop("hidden", None)
        if phase == "start":
            r["run"] = {"pc": pc, "at": t}
        else:
            level = body["level"]
            if level not in LEVELS:
                raise ValueError("nivel no válido")
            behind = body.get("behind")
            r["last"] = {"pc": pc, "at": t, "level": level, "summary": _txt(body.get("summary"), 200), "detail": _txt(body.get("detail"), 1500),
                         "behind": behind if isinstance(behind, int) and not isinstance(behind, bool) else None}
            if (r.get("run") or {}).get("pc") == pc:
                r["run"] = None
            r.setdefault("pcs", {})[pc] = t
        save(d)
    return {"ok": True}


def hide(body):
    """Quita de la lista una tarea de un ordenador que ya no se usa. Vuelve sola si avisa otra vez."""
    task = body["task"]
    if task not in PC_TASKS:
        raise ValueError("tarea no válida")
    with LOCK:
        d = load()
        d["tasks"][task] = {"hidden": True}
        save(d)
    return {"ok": True}


def pc_rows(now):
    with LOCK:
        d = load()
        if not d.get("since"):               # desde cuándo se vigila: «nunca» no avisa hasta que pasa el plazo
            d["since"] = iso(now)
            try:
                save(d)
            except OSError:
                pass
    limit, out = timedelta(days=PC_DAYS), []
    for tid, name in PC_TASKS.items():
        r = d["tasks"].get(tid) or {}
        if r.get("hidden"):
            continue
        last, run = r.get("last") or {}, r.get("run") or {}
        row = {"id": tid, "name": name, "where": "pc", "pc": last.get("pc") or run.get("pc"), "at": last.get("at"), "state": last.get("level") or "never",
               "summary": last.get("summary") or "", "detail": last.get("detail") or "", "alert": last.get("level") in ("warn", "bad")}
        started, ended = when(run.get("at")), when(last.get("at"))
        running = bool(started and now - started < timedelta(hours=HALF_HOURS))
        if started and not running:
            row.update(state="warn", alert=True, at=run["at"], pc=run["pc"], detail=row["detail"],
                       summary="se quedó a medias: el ordenador se apagó o Windows la cortó")
        elif ended and not running and now - ended > limit:
            row.update(state="warn" if row["state"] == "ok" else row["state"], alert=True, summary=f"no se ejecuta desde hace {(now - ended).days} días")
        elif not last and not running:
            row.update(summary="todavía no se ha ejecutado", alert=now - (when(d["since"]) or now) > limit)
        row["running"] = running
        if running and not last:
            row["summary"] = ""
        both = [pc for pc, at in (r.get("pcs") or {}).items() if when(at) and now - when(at) < limit]
        if tid in SOLO_UNO and len(both) > 1:
            row.update(state="bad" if row["state"] == "bad" else "warn", alert=True,
                       summary="la ejecutan dos ordenadores (" + " y ".join(sorted(both)) + "): quítala de uno")
        if last.get("behind"):
            row.update(state=row["state"] if row["state"] == "bad" else "warn", alert=True,
                       summary=(row["summary"] + " · " if row["summary"] else "") + "código atrasado: falta un git pull")
        out.append(row)
    return out


def _srow(tid, name, at, now, ok, summary, detail="", never="todavía no se ha ejecutado", days=SERVER_DAYS):
    t = when(at)
    if not t:
        return {"id": tid, "name": name, "where": "server", "pc": None, "at": None, "state": "bad" if not ok else "never", "alert": True, "summary": summary if not ok else never, "detail": detail, "running": False}
    late = now - t > timedelta(days=days)
    return {"id": tid, "name": name, "where": "server", "pc": None, "at": iso(t), "state": "bad" if not ok else "warn" if late else "ok", "alert": late or not ok,
            "summary": summary if not ok or not late else f"no se ejecuta desde hace {(now - t).days} días", "detail": detail, "running": False}


def health_row(now):
    """El vigilante deja una marca en cada pasada; en su registro, una línea por reinicio."""
    try:
        at = datetime.fromtimestamp(os.stat(health_stamp()).st_mtime, timezone.utc)
    except OSError:
        at = None
    lines = []
    try:
        with open(health_log(), encoding="utf-8", errors="replace") as f:
            lines = [x.strip() for x in f.readlines()[-200:] if "reiniciando" in x]
    except OSError:
        pass
    recent = [x for x in lines if when(x[:19]) and now - when(x[:19]) < timedelta(days=7)]
    today = [x for x in recent if now - when(x[:19]) < timedelta(days=1)]
    row = {"id": "vigilante", "name": "Vigilante del servidor", "where": "server", "pc": None, "at": iso(at) if at else None, "running": False, "detail": "\n".join(recent[-10:]),
           "summary": f"{len(recent)} reinicio{'s' if len(recent) != 1 else ''} en 7 días" if recent else "sin reinicios en 7 días"}
    if not at or now - at > timedelta(hours=HEALTH_HOURS):
        row.update(state="bad" if at else "never", alert=True, summary="no está pasando")
    else:
        many = len(today) > 1                   # uno suelto puede ser un despliegue que coincidió con la pasada
        row.update(state="warn" if many else "ok", alert=many)
    return row


def backup_row(now, backup_dir, videos_db):
    """La copia de anoche: la de los problemas y, si hay biblioteca de vídeos, también la suya."""
    last = {}
    try:
        for n in os.listdir(os.path.join(backup_dir, "daily")):
            for pre in ("tsumeVault_", "videos_"):
                if n.startswith(pre) and n.endswith(".db.gz"):
                    last[pre] = max(last.get(pre, 0), os.stat(os.path.join(backup_dir, "daily", n)).st_mtime)
    except OSError:
        pass
    at = {k: datetime.fromtimestamp(v, timezone.utc) for k, v in last.items()}
    main = at.get("tsumeVault_")
    row = _srow("backup", "Copia de seguridad", iso(main) if main else None, now, True, "problemas y repasos", never="no hay ninguna copia")
    if main and os.path.isfile(videos_db):
        v = at.get("videos_")
        since = when(load().get("since")) or now    # recién estrenada, la biblioteca aún no ha pasado por una copia
        if v and main - v < timedelta(hours=12):
            row["summary"] = "problemas, repasos y vídeos" if row["state"] == "ok" else row["summary"]
        elif v or now - since > timedelta(days=SERVER_DAYS):
            row.update(state="bad", alert=True, summary="falta la copia de la biblioteca de vídeos")
    if not main:
        row["state"] = "bad"
    return row


def server_rows(now, *, backup_dir, videos_db, fox=None, videos=None, archivo=None):
    rows = [health_row(now), backup_row(now, backup_dir, videos_db)]
    if fox:
        err, n = fox.get("last_error"), fox.get("last_new")
        rows.append(_srow("fox", "Partidas de Fox", fox.get("last_ok_at"), now, not err, err or (f"{n} nuevas" if n else "sin partidas nuevas")))
    if videos and videos.get("channels"):
        errs = videos.get("errors") or []
        bad = errs or ([] if videos.get("key") else ["falta la clave de YouTube en el servidor"])
        rows.append(_srow("canales", "Canales de vídeos", videos.get("ok_at"), now, not bad, bad[0] if len(bad) == 1 else f"{len(bad)} canales con error" if bad else f"{videos['channels']} canal{'es' if videos['channels'] != 1 else ''}", "\n".join(bad)))
    if archivo:
        p = archivo.get("pasada") or {}
        ok, g = not p or bool(p.get("ok")), p.get("gte") or {}
        rows.append(_srow("archivo", "Archivo de partidas", p.get("fin"), now, ok, ("falló: " + ", ".join(p.get("fallos") or ["?"])) if not ok else f"{g['bajadas_hoy']} partidas bajadas" if g.get("bajadas_hoy") else "sin partidas nuevas"))
    return rows


POST_ROUTES = {"/tasks/report": report, "/tasks/hide": hide}
