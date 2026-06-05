"""
PZBot - Project Zomboid Discord Notifier
Versión completa con:
- Notificaciones automáticas (arranque, apagado, jugadores)
- Integración AMP (horarios de reinicio, auto-start)
- Detector de actualizaciones de mods (Steam Workshop API)
- Perk Parser
- Gestión de mods desde Discord
- Backup desde Discord
- Comandos RCON encapsulados
- Tres canales: general, admin, logs
"""

import os
import re
import time
import json
import shutil
import threading
import psutil
import configparser
import requests
import discord
from discord.ext import commands, tasks
from mcrcon import MCRcon
from datetime import datetime, timezone, timedelta
from dotenv import dotenv_values
import pytz

# ─────────────────────────────────────────
#  Configuración
# ─────────────────────────────────────────
config = dotenv_values(os.path.join(os.path.dirname(__file__), ".env"))

WEBHOOK_URL       = config.get("WEBHOOK_URL", "")
DISCORD_TOKEN     = config.get("DISCORD_TOKEN", "")
CHANNEL_GENERAL   = int(config.get("CHANNEL_GENERAL", 0))
CHANNEL_ADMIN     = int(config.get("CHANNEL_ADMIN", 0))
CHANNEL_LOGS      = int(config.get("CHANNEL_LOGS", 0))

RCON_HOST         = config.get("RCON_HOST", "127.0.0.1")
RCON_PORT         = int(config.get("RCON_PORT", 27015))
RCON_PASSWORD     = config.get("RCON_PASSWORD", "")

AMP_INSTANCE_URL  = config.get("AMP_INSTANCE_URL", "http://localhost:8085").rstrip("/")
AMP_USER          = config.get("AMP_USER", "")
AMP_PASSWORD      = config.get("AMP_PASSWORD", "")
AMP_TZ            = pytz.timezone(config.get("AMP_TIMEZONE", "Europe/Madrid"))

LOG_PATH          = config.get("LOG_PATH", "")
SERVER_NAME       = config.get("SERVER_NAME", "PZEsmap01")
SERVER_ADDRESS    = config.get("SERVER_ADDRESS", "")
COMMAND_PREFIX    = config.get("COMMAND_PREFIX", "!")

# Ruta al servertest.ini para gestión de mods
SERVER_INI_PATH   = config.get("SERVER_INI_PATH", "")
# Ruta al directorio de backups (opcional)
BACKUP_SRC_PATH   = config.get("BACKUP_SRC_PATH", "")
BACKUP_DST_PATH   = config.get("BACKUP_DST_PATH", "")

# Intervalo en minutos para comprobar actualizaciones de mods
MOD_CHECK_INTERVAL = int(config.get("MOD_CHECK_INTERVAL", 30))
# Minutos antes del reinicio por update de mod
MOD_UPDATE_RESTART_DELAY = int(config.get("MOD_UPDATE_RESTART_DELAY", 10))

# ─────────────────────────────────────────
#  Estado global
# ─────────────────────────────────────────
server_start_time: datetime | None = None
next_restart_time: datetime | None = None
next_start_time:   datetime | None = None
amp_session_id:    str | None = None
restart_in_progress = False
# Cache de versiones de mods: {workshop_id: last_update_timestamp}
mod_version_cache: dict[str, int] = {}
# Cache de perks: {username: {skill: level, ...}}
perk_cache: dict[str, dict] = {}
perk_cache_time: datetime | None = None
PERK_CACHE_DURATION = int(config.get("PERK_CACHE_DURATION", 30))  # minutos

# ─────────────────────────────────────────
#  Colores y emojis
# ─────────────────────────────────────────
COLOR = {
    "online":  0x57F287,
    "offline": 0xED4245,
    "join":    0x5865F2,
    "leave":   0xFEE75C,
    "warning": 0xFFA500,
    "status":  0x5865F2,
    "info":    0x99AAB5,
    "mod":     0x9B59B6,
    "backup":  0x2ECC71,
    "error":   0xED4245,
}
EMOJI = {
    "online":  "🟢",
    "offline": "🔴",
    "join":    "📥",
    "leave":   "📤",
    "warning": "⚠️",
    "status":  "📊",
    "clock":   "🕐",
    "uptime":  "⏱️",
    "restart": "🔄",
    "mod":     "🧩",
    "backup":  "💾",
    "error":   "❌",
    "skull":   "💀",
    "wrench":  "🔧",
    "boot":    "🥾",
}

WEEKDAY_MAP = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
}

# ─────────────────────────────────────────
#  Utilidades de tiempo
# ─────────────────────────────────────────
def format_uptime(start: datetime) -> str:
    delta = datetime.now(timezone.utc) - start
    h, rem = divmod(int(delta.total_seconds()), 3600)
    m, s   = divmod(rem, 60)
    return f"{h}h {m}m" if h > 0 else f"{m}m {s}s"

def format_time_left(target: datetime) -> str:
    delta = target - datetime.now(timezone.utc)
    total = int(delta.total_seconds())
    if total <= 0:
        return "inminente"
    h, rem = divmod(total, 3600)
    m, _   = divmod(rem, 60)
    return f"{h}h {m}m" if h > 0 else f"{m}m"

# ─────────────────────────────────────────
#  Webhook
# ─────────────────────────────────────────
def send_to_channel(title: str, description: str, color: int,
                    fields: list = None, channel: str = "general"):
    """
    Envía un embed a un canal de Discord via el bot.
    channel: 'general' | 'admin' | 'logs'
    Se encola para ejecutarse en el loop del bot.
    """
    import asyncio

    async def _send():
        channel_id = {
            "general": CHANNEL_GENERAL,
            "admin":   CHANNEL_ADMIN,
            "logs":    CHANNEL_LOGS,
        }.get(channel, CHANNEL_GENERAL)

        ch = bot.get_channel(channel_id)
        if not ch:
            print(f"[BOT] Canal '{channel}' ({channel_id}) no encontrado.")
            return

        embed = discord.Embed(
            title=title,
            description=description,
            color=color,
            timestamp=datetime.now(timezone.utc),
        )
        if fields:
            for f in fields:
                embed.add_field(name=f["name"], value=f["value"],
                                inline=f.get("inline", False))
        embed.set_footer(text=SERVER_NAME)
        try:
            await ch.send(embed=embed)
        except Exception as e:
            print(f"[BOT SEND ERROR] {e}")

    # Programar en el loop del bot (thread-safe)
    try:
        asyncio.run_coroutine_threadsafe(_send(), bot.loop)
    except Exception as e:
        print(f"[BOT QUEUE ERROR] {e}")

# Alias para compatibilidad con el código existente
def send_webhook(title: str, description: str, color: int,
                 fields: list = None, channel: str = "general"):
    send_to_channel(title, description, color, fields, channel)

# ─────────────────────────────────────────
#  AMP API
# ─────────────────────────────────────────
AMP_HEADERS = {"Content-Type": "application/json", "Accept": "application/json"}

def amp_login() -> str | None:
    global amp_session_id
    try:
        resp = requests.post(f"{AMP_INSTANCE_URL}/API/Core/Login", json={
            "username": AMP_USER, "password": AMP_PASSWORD,
            "token": "", "rememberMe": False,
        }, headers=AMP_HEADERS, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        if data.get("success"):
            amp_session_id = data["sessionID"]
            print(f"[AMP] Login OK, sesión: {amp_session_id[:8]}...")
            return amp_session_id
        print(f"[AMP] Login fallido: {data.get('resultReason', '?')}")
    except Exception as e:
        print(f"[AMP LOGIN ERROR] {e}")
    return None

def amp_call(endpoint: str, params: dict = None) -> dict | None:
    global amp_session_id
    if not amp_session_id:
        amp_login()
    if not amp_session_id:
        return None
    body = {"SESSIONID": amp_session_id}
    if params:
        body.update(params)
    try:
        resp = requests.post(f"{AMP_INSTANCE_URL}/API/{endpoint}",
                             json=body, headers=AMP_HEADERS, timeout=10)
        if resp.status_code == 401 or "Session.Exists" in resp.text:
            amp_session_id = None
            amp_login()
            if amp_session_id:
                body["SESSIONID"] = amp_session_id
                resp = requests.post(f"{AMP_INSTANCE_URL}/API/{endpoint}",
                                     json=body, headers=AMP_HEADERS, timeout=10)
        resp.raise_for_status()
        return resp.json()
    except Exception as e:
        print(f"[AMP API ERROR] {endpoint}: {e}")
        return None

def amp_start_server():
    """Arranca el servidor via AMP."""
    return amp_call("Core/Start")

def amp_stop_server():
    """Para el servidor via AMP."""
    return amp_call("Core/Stop")

# ─────────────────────────────────────────
#  AMP Schedule
# ─────────────────────────────────────────
def _parse_trigger_description(description: str) -> datetime | None:
    from datetime import timedelta
    desc = description.lower().strip()
    now_local = datetime.now(AMP_TZ)
    time_match = re.search(r'at\s+(\d{1,2}):(\d{2})', desc)
    if not time_match:
        return None
    hour, minute = int(time_match.group(1)), int(time_match.group(2))

    excluded_days = set()
    except_match = re.search(r'except\s+(.+)$', desc)
    if except_match:
        for day_name, day_num in WEEKDAY_MAP.items():
            if day_name in except_match.group(1):
                excluded_days.add(day_num)

    specific_day = None
    if not except_match:
        for day_name, day_num in WEEKDAY_MAP.items():
            if day_name in desc:
                specific_day = day_num
                break

    candidate = now_local.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if specific_day is not None:
        days_ahead = (specific_day - candidate.weekday()) % 7
        if days_ahead == 0 and candidate <= now_local:
            days_ahead = 7
        candidate += timedelta(days=days_ahead)
    else:
        if candidate <= now_local:
            candidate += timedelta(days=1)
        for _ in range(7):
            if candidate.weekday() not in excluded_days:
                break
            candidate += timedelta(days=1)
        else:
            return None
    return candidate.astimezone(timezone.utc)

def amp_get_schedule() -> list[dict]:
    data = amp_call("Core/GetScheduleData")
    if not data:
        return []
    events = []
    now = datetime.now(timezone.utc)
    try:
        for trigger in data.get("PopulatedTriggers", []):
            if trigger.get("EnabledState", 0) != 1:
                continue
            tasks_list = trigger.get("Tasks", [])
            if not tasks_list:
                continue
            action = None
            for t in tasks_list:
                method = t.get("TaskMethodName", "")
                if "Restart" in method:   action = "restart"; break
                elif "Stop" in method:    action = "stop";    break
                elif "Start" in method:   action = "start";   break
                elif "Update" in method:  action = "update";  break
            if not action:
                continue
            description = trigger.get("Description", "")
            next_run = _parse_trigger_description(description)
            if next_run and next_run > now:
                events.append({"next_run": next_run, "description": description, "action": action})
    except Exception as e:
        print(f"[AMP SCHEDULE ERROR] {e}")
    return sorted(events, key=lambda x: x["next_run"])

# ─────────────────────────────────────────
#  RCON
# ─────────────────────────────────────────
def rcon_command(cmd: str) -> str:
    try:
        with MCRcon(RCON_HOST, RCON_PASSWORD, port=RCON_PORT, timeout=5) as mcr:
            return mcr.command(cmd).strip()
    except Exception as e:
        return f"[RCON ERROR] {e}"

def get_player_list() -> tuple[list[str], bool]:
    resp = rcon_command("players")
    if resp.startswith("[RCON ERROR]"):
        return [], False
    return [l.lstrip("-").strip() for l in resp.splitlines() if l.strip().startswith("-")], True

def rcon_broadcast(msg: str):
    rcon_command(f'servermsg "{msg}"')

# ─────────────────────────────────────────
#  Gestión de mods (servertest.ini)
# ─────────────────────────────────────────
def _read_ini_raw() -> dict:
    """Lee el servertest.ini (formato clave=valor sin secciones) como diccionario."""
    raw = {}
    if not SERVER_INI_PATH or not os.path.exists(SERVER_INI_PATH):
        return raw
    with open(SERVER_INI_PATH, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, _, v = line.partition("=")
            raw[k.strip()] = v.strip()
    return raw

def get_mod_ids() -> tuple[list[str], list[str]]:
    """Devuelve (workshop_ids, mod_ids) del servertest.ini."""
    raw = _read_ini_raw()
    workshop = [x.strip() for x in raw.get("WorkshopItems", "").split(";") if x.strip()]
    mods     = [x.strip() for x in raw.get("Mods", "").split(";") if x.strip()]
    return workshop, mods

def _set_ini_value(key: str, value: str):
    """Escribe un valor en el ini sin secciones (formato PZ)."""
    lines = []
    found = False
    with open(SERVER_INI_PATH, "r") as f:
        for line in f:
            if line.startswith(f"{key}="):
                lines.append(f"{key}={value}\n")
                found = True
            else:
                lines.append(line)
    if not found:
        lines.append(f"{key}={value}\n")
    with open(SERVER_INI_PATH, "w") as f:
        f.writelines(lines)

def add_mod(workshop_id: str, mod_id: str) -> bool:
    workshop_ids, mod_ids = get_mod_ids()
    if workshop_id in workshop_ids:
        return False
    workshop_ids.append(workshop_id)
    mod_ids.append(mod_id)
    _set_ini_value("WorkshopItems", ";".join(workshop_ids))
    _set_ini_value("Mods", ";".join(mod_ids))
    return True

def remove_mod(workshop_id: str) -> bool:
    workshop_ids, mod_ids = get_mod_ids()
    if workshop_id not in workshop_ids:
        return False
    idx = workshop_ids.index(workshop_id)
    workshop_ids.pop(idx)
    if idx < len(mod_ids):
        mod_ids.pop(idx)
    _set_ini_value("WorkshopItems", ";".join(workshop_ids))
    _set_ini_value("Mods", ";".join(mod_ids))
    return True

# ─────────────────────────────────────────
#  Steam Workshop — detección de updates
# ─────────────────────────────────────────
STEAM_API = "https://api.steampowered.com/ISteamRemoteStorage/GetPublishedFileDetails/v1/"

def get_steam_mod_updates(workshop_ids: list[str]) -> dict[str, int]:
    """Consulta Steam API y devuelve {id: time_updated}."""
    if not workshop_ids:
        return {}
    try:
        payload = {"itemcount": len(workshop_ids)}
        for i, wid in enumerate(workshop_ids):
            payload[f"publishedfileids[{i}]"] = wid
        resp = requests.post(STEAM_API, data=payload, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        result = {}
        for item in data.get("response", {}).get("publishedfiledetails", []):
            result[str(item["publishedfileid"])] = item.get("time_updated", 0)
        return result
    except Exception as e:
        print(f"[STEAM API ERROR] {e}")
        return {}

def check_mod_updates(bot) -> list[str]:
    """
    Compara versiones actuales con caché.
    Devuelve lista de IDs con updates nuevos.
    """
    global mod_version_cache
    workshop_ids, _ = get_mod_ids()
    if not workshop_ids:
        return []
    current = get_steam_mod_updates(workshop_ids)
    updated = []
    for wid, ts in current.items():
        if wid in mod_version_cache and mod_version_cache[wid] < ts:
            updated.append(wid)
    mod_version_cache = current
    return updated

# ─────────────────────────────────────────
#  Perk Parser
# ─────────────────────────────────────────
def find_latest_perk_log() -> str | None:
    """Busca el log de perks más reciente en la carpeta de logs."""
    try:
        candidates = []
        for root, _, files in os.walk(LOG_PATH):
            for f in files:
                if "PerkLog" in f and f.endswith(".txt"):
                    candidates.append(os.path.join(root, f))
        return max(candidates, key=os.path.getmtime) if candidates else None
    except Exception as e:
        print(f"[PERK LOG ERROR] {e}")
        return None

def parse_perks(username: str) -> dict | None:
    """
    Parsea el PerkLog y devuelve las habilidades del jugador.
    Formato típico de línea PZ:
    NombreJugador , Fitness=3, Strength=5, Nimble=2, ...
    """
    global perk_cache, perk_cache_time

    # Usar caché si es válida
    now = datetime.now(timezone.utc)
    if (perk_cache_time and
            (now - perk_cache_time).total_seconds() < PERK_CACHE_DURATION * 60 and
            username in perk_cache):
        return perk_cache[username]

    log_file = find_latest_perk_log()
    if not log_file:
        return None

    found = {}
    try:
        with open(log_file, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                # Buscar la última línea del jugador
                if username.lower() in line.lower():
                    perks = {}
                    # Parsear pares Skill=nivel
                    for match in re.finditer(r'(\w+)=(\d+)', line):
                        perks[match.group(1)] = int(match.group(2))
                    if perks:
                        found = perks
        if found:
            perk_cache[username] = found
            perk_cache_time = now
            return found
    except Exception as e:
        print(f"[PERK PARSE ERROR] {e}")
    return None

# ─────────────────────────────────────────
#  Reinicio programado
# ─────────────────────────────────────────
def schedule_restart(minutes: int, initiated_by: str = "sistema", reason: str = "reinicio programado"):
    global restart_in_progress, next_restart_time

    if restart_in_progress:
        return False

    warning_minutes = [t for t in [60, 30, 15, 5, 1] if t < minutes]

    def _run():
        global restart_in_progress, next_restart_time
        restart_in_progress = True
        next_restart_time = datetime.now(timezone.utc) + timedelta(minutes=minutes)

        send_webhook(
            title=f"{EMOJI['restart']} Reinicio programado",
            description=f"**{reason}**\nIniciado por: **{initiated_by}**\nEl servidor se reiniciará en **{minutes} minutos**.",
            color=COLOR["warning"],
            channel="general",
        )
        rcon_broadcast(f"[AVISO] El servidor se reiniciara en {minutes} minutos. Motivo: {reason}")

        elapsed = 0
        for warn in warning_minutes:
            wait = minutes - warn - elapsed
            if wait > 0:
                time.sleep(wait * 60)
                elapsed = minutes - warn
            if not restart_in_progress:
                return
            label = f"{warn} minuto{'s' if warn > 1 else ''}"
            rcon_broadcast(f"[AVISO] Reinicio en {label}!")
            send_webhook(
                title=f"{EMOJI['clock']} Reinicio en {label}",
                description=f"**{SERVER_NAME}** se reiniciará en {label}.",
                color=COLOR["warning"],
                channel="general",
            )

        remaining = minutes - elapsed - 1
        if remaining > 0:
            time.sleep(remaining * 60)
        if not restart_in_progress:
            return

        rcon_broadcast("[AVISO] El servidor se reinicia AHORA. Hasta luego!")
        time.sleep(3)
        rcon_command("quit")
        restart_in_progress = False
        next_restart_time = None

    threading.Thread(target=_run, daemon=True).start()
    return True

def abort_restart() -> bool:
    global restart_in_progress
    if not restart_in_progress:
        return False
    restart_in_progress = False
    rcon_broadcast("[AVISO] El reinicio programado ha sido cancelado.")
    return True

# ─────────────────────────────────────────
#  Backup
# ─────────────────────────────────────────
BACKUP_RETENTION_DAYS = int(config.get("BACKUP_RETENTION_DAYS", 7))

def do_backup() -> str | None:
    """
    Crea un backup comprimido en .tar.gz del directorio del servidor.
    Elimina automáticamente los backups con más de BACKUP_RETENTION_DAYS días.
    """
    if not BACKUP_SRC_PATH or not BACKUP_DST_PATH:
        return None
    try:
        import tarfile
        os.makedirs(BACKUP_DST_PATH, exist_ok=True)

        # Crear backup
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        dest = os.path.join(BACKUP_DST_PATH, f"pz_backup_{timestamp}.tar.gz")
        with tarfile.open(dest, "w:gz") as tar:
            tar.add(BACKUP_SRC_PATH, arcname=os.path.basename(BACKUP_SRC_PATH))
        print(f"[BACKUP] Creado: {dest}")

        # Limpiar backups antiguos (> BACKUP_RETENTION_DAYS días)
        cutoff = datetime.now().timestamp() - (BACKUP_RETENTION_DAYS * 86400)
        deleted = []
        for f in os.listdir(BACKUP_DST_PATH):
            if f.startswith("pz_backup_") and f.endswith(".tar.gz"):
                fpath = os.path.join(BACKUP_DST_PATH, f)
                if os.path.getmtime(fpath) < cutoff:
                    os.remove(fpath)
                    deleted.append(f)
                    print(f"[BACKUP] Eliminado por antigüedad: {f}")

        return dest
    except Exception as e:
        print(f"[BACKUP ERROR] {e}")
        return None

# ─────────────────────────────────────────
#  Log watcher
# ─────────────────────────────────────────
def find_latest_log() -> str | None:
    try:
        if not os.path.isdir(LOG_PATH):
            return None
        candidates = []
        for root, _, files in os.walk(LOG_PATH):
            for f in files:
                if f.endswith(".txt"):
                    candidates.append(os.path.join(root, f))
        return max(candidates, key=os.path.getmtime) if candidates else None
    except Exception as e:
        print(f"[LOG FINDER ERROR] {e}")
        return None

def _extract_name(line: str, event: str) -> str | None:
    try:
        parts = line.split('"')
        keyword = "connect" if event == "connect" else "disconnect"
        for i, p in enumerate(parts):
            if keyword in p.lower() and i > 0:
                name = parts[i - 1].strip()
                if name and len(name) > 1:
                    return name
    except Exception:
        pass
    return None

def process_log_line(line: str):
    global server_start_time

    if "SERVER STARTED" in line or "LuaNet: Initialization" in line:
        server_start_time = datetime.now(timezone.utc)
        send_webhook(
            title=f"{EMOJI['online']} Servidor Online",
            description=f"**{SERVER_NAME}** está listo para conectar.",
            color=COLOR["online"],
            fields=[{"name": "Dirección", "value": f"`{SERVER_ADDRESS}`", "inline": True}],
            channel="general",
        )

    elif "SERVER SHUTDOWN" in line or "Exiting server" in line:
        send_webhook(
            title=f"{EMOJI['offline']} Servidor Offline",
            description=f"**{SERVER_NAME}** se ha apagado.",
            color=COLOR["offline"],
            channel="general",
        )
        server_start_time = None

    elif '" connected"' in line or re.search(r'connected[\s"]', line, re.I):
        name = _extract_name(line, "connect")
        if name:
            players, _ = get_player_list()
            send_webhook(
                title=f"{EMOJI['join']} Jugador conectado",
                description=f"**{name}** ha entrado al servidor.",
                color=COLOR["join"],
                fields=[{"name": "Online", "value": str(len(players)), "inline": True}],
                channel="admin",
            )

    elif "disconnected" in line.lower() and '"' in line:
        name = _extract_name(line, "disconnect")
        if name:
            send_webhook(
                title=f"{EMOJI['leave']} Jugador desconectado",
                description=f"**{name}** ha salido del servidor.",
                color=COLOR["leave"],
                channel="admin",
            )

def watch_logs():
    print("[WATCHER] Iniciando monitorización de logs...")
    current_log = None
    fh = None
    while True:
        try:
            latest = find_latest_log()
            if latest != current_log:
                if fh:
                    fh.close()
                current_log = latest
                if current_log:
                    fh = open(current_log, "r", encoding="utf-8", errors="replace")
                    fh.seek(0, 2)
                    print(f"[WATCHER] Leyendo: {current_log}")
            if fh:
                line = fh.readline()
                if line:
                    process_log_line(line.strip())
                else:
                    time.sleep(0.3)
            else:
                time.sleep(5)
        except Exception as e:
            print(f"[WATCHER ERROR] {e}")
            time.sleep(5)

# ─────────────────────────────────────────
#  Bot de Discord
# ─────────────────────────────────────────
intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix=COMMAND_PREFIX, intents=intents)

def is_general_channel():
    async def predicate(ctx):
        return CHANNEL_GENERAL == 0 or ctx.channel.id == CHANNEL_GENERAL
    return commands.check(predicate)

def is_admin_channel():
    async def predicate(ctx):
        return CHANNEL_ADMIN == 0 or ctx.channel.id == CHANNEL_ADMIN
    return commands.check(predicate)

def is_logs_channel():
    async def predicate(ctx):
        return CHANNEL_LOGS == 0 or ctx.channel.id == CHANNEL_LOGS
    return commands.check(predicate)

def has_admin_role():
    return commands.has_any_role("Admin", "admin")

def has_mod_role():
    return commands.has_any_role("Admin", "Moderator", "admin", "moderator")

# ─── Eventos del bot ────────────────────────────────────────────────────────
@bot.event
async def on_ready():
    print(f"[BOT] Conectado como {bot.user} ({bot.user.id})")
    await bot.change_presence(activity=discord.Game(name=f"{SERVER_NAME} | {COMMAND_PREFIX}status"))
    refresh_schedule.start()
    check_mods_task.start()
    check_server_alive.start()

# ─── Tareas periódicas ───────────────────────────────────────────────────────
@tasks.loop(minutes=10)
async def refresh_schedule():
    global next_restart_time, next_start_time
    events = amp_get_schedule()
    stops  = [e for e in events if e["action"] in ("stop", "restart")]
    starts = [e for e in events if e["action"] == "start"]
    next_restart_time = stops[0]["next_run"]  if stops  else None
    next_start_time   = starts[0]["next_run"] if starts else None
    if next_restart_time:
        print(f"[AMP] Próximo stop/reinicio: {next_restart_time} ({stops[0]['description']})")
    if next_start_time:
        print(f"[AMP] Próximo start: {next_start_time} ({starts[0]['description']})")

@tasks.loop(minutes=MOD_CHECK_INTERVAL)
async def check_mods_task():
    """Comprueba actualizaciones de mods en Steam Workshop."""
    if not SERVER_INI_PATH:
        return
    updated = check_mod_updates(bot)
    if not updated:
        return

    log_channel = bot.get_channel(CHANNEL_LOGS)
    names = []
    for wid in updated:
        url = f"https://steamcommunity.com/sharedfiles/filedetails/?id={wid}"
        names.append(f"• [{wid}]({url})")

    msg = "\n".join(names)
    send_webhook(
        title=f"{EMOJI['mod']} Actualizaciones de mods detectadas",
        description=f"Los siguientes mods tienen una actualización disponible:\n{msg}\n\nEl servidor se reiniciará en **{MOD_UPDATE_RESTART_DELAY} minutos**.",
        color=COLOR["mod"],
        channel="logs",
    )
    if log_channel:
        embed = discord.Embed(
            title=f"{EMOJI['mod']} Mods actualizados",
            description=msg,
            color=COLOR["mod"],
        )
        await log_channel.send(embed=embed)

    schedule_restart(MOD_UPDATE_RESTART_DELAY, initiated_by="Bot (mod update)", reason="actualización de mods")

@tasks.loop(minutes=2)
async def check_server_alive():
    """
    Detecta si el servidor se ha caído y lo relanza via AMP.
    Solo actúa si estamos en horario activo, es decir:
    - El próximo start ya pasó (el servidor debería haber arrancado)
    - El próximo stop aún no ha llegado (no es hora de cerrar)
    """
    _, is_online = get_player_list()
    if is_online:
        return

    now = datetime.now(timezone.utc)
    events = amp_get_schedule()

    # Buscar el último start que ya haya pasado
    past_starts = [e for e in events if e["action"] == "start" and e["next_run"] > now]
    # next_start_time es el PRÓXIMO start → el anterior sería next_start - 1 día aprox
    # Si next_start_time está a más de 1 min en el futuro, el servidor NO debería estar activo aún
    if next_start_time and (next_start_time - now).total_seconds() > 60:
        # El próximo arranque aún no ha llegado → servidor correctamente apagado
        return

    # Si el próximo evento es un stop/restart y estamos cerca de él, no hacer nada
    if next_restart_time and (next_restart_time - now).total_seconds() < 300:
        # Quedan menos de 5 min para el stop programado → no arrancar
        return

    # Si llegamos aquí: el servidor debería estar activo pero no responde
    log_channel = bot.get_channel(CHANNEL_LOGS)
    print("[AUTO-START] Servidor caído en horario activo. Intentando arrancar via AMP...")
    send_webhook(
        title=f"{EMOJI['boot']} Auto-start activado",
        description="El servidor no responde en horario activo. Intentando arrancar via AMP...",
        color=COLOR["warning"],
        channel="logs",
    )
    if log_channel:
        await log_channel.send(embed=discord.Embed(
            title=f"{EMOJI['boot']} Auto-start",
            description="Servidor caído en horario activo. Arrancando via AMP...",
            color=COLOR["warning"],
        ))
    result = amp_start_server()
    if result:
        print("[AUTO-START] Comando enviado a AMP.")
    else:
        print("[AUTO-START] Error al enviar comando a AMP.")
        if log_channel:
            await log_channel.send(embed=discord.Embed(
                title=f"{EMOJI['error']} Auto-start fallido",
                description="No se pudo arrancar el servidor via AMP.",
                color=COLOR["error"],
            ))

# ═══════════════════════════════════════════
#  COMANDOS — CANAL GENERAL
# ═══════════════════════════════════════════

@bot.command(name="status")
@is_general_channel()
async def status(ctx):
    """Estado del servidor: jugadores, uptime y próximo evento."""
    players, is_online = get_player_list()
    embed = discord.Embed(
        title=f"{EMOJI['status']} Estado de {SERVER_NAME}",
        color=COLOR["status"] if is_online else COLOR["offline"],
        timestamp=datetime.now(timezone.utc),
    )
    if not is_online:
        embed.description = f"{EMOJI['offline']} El servidor está offline."
        if next_start_time:
            local_start = next_start_time.astimezone(AMP_TZ)
            embed.add_field(
                name=f"{EMOJI['online']} Próximo inicio",
                value=f"En {format_time_left(next_start_time)} ({local_start.strftime('%H:%M')} hora local)",
                inline=False,
            )
    else:
        embed.add_field(name="Estado",    value=f"{EMOJI['online']} Online", inline=True)
        embed.add_field(name="Jugadores", value=str(len(players)),           inline=True)
        embed.add_field(name="Dirección", value=f"`{SERVER_ADDRESS}`",       inline=True)
        if server_start_time:
            embed.add_field(name=f"{EMOJI['uptime']} Tiempo activo",
                            value=format_uptime(server_start_time), inline=True)
        if next_restart_time:
            local_time = next_restart_time.astimezone(AMP_TZ)
            label = "Reinicio en curso" if restart_in_progress else "Próximo reinicio"
            embed.add_field(
                name=f"{EMOJI['restart']} {label}",
                value=f"En {format_time_left(next_restart_time)} ({local_time.strftime('%H:%M')} hora local)",
                inline=True,
            )
        embed.add_field(
            name="Conectados",
            value="\n".join(f"• {p}" for p in players) if players else "*Nadie por ahora*",
            inline=False,
        )
    embed.set_footer(text=SERVER_NAME)
    await ctx.send(embed=embed)


@bot.command(name="jugadores")
@is_general_channel()
async def jugadores(ctx):
    players, is_online = get_player_list()
    if not is_online:
        await ctx.send(f"{EMOJI['offline']} El servidor no está online.")
        return
    if not players:
        await ctx.send("*No hay nadie conectado ahora mismo.*")
        return
    embed = discord.Embed(
        title=f"👥 Jugadores en {SERVER_NAME} ({len(players)})",
        description="\n".join(f"• {p}" for p in players),
        color=COLOR["status"],
    )
    await ctx.send(embed=embed)


@bot.command(name="reinicios")
@is_general_channel()
async def reinicios(ctx):
    events = amp_get_schedule()
    if not events:
        await ctx.send("No se encontraron eventos programados en AMP.")
        return
    action_emoji = {"restart": "🔄", "stop": "🔴", "start": "🟢", "update": "⬆️"}
    lines = [
        f"{action_emoji.get(e['action'], '•')} {e['next_run'].astimezone(AMP_TZ).strftime('%H:%M')} — {e['description']} (en {format_time_left(e['next_run'])})"
        for e in events[:6]
    ]
    embed = discord.Embed(
        title=f"{EMOJI['restart']} Horario del servidor",
        description="\n".join(lines),
        color=COLOR["info"],
    )
    await ctx.send(embed=embed)


# ═══════════════════════════════════════════
#  COMANDOS — CANAL ADMIN
# ═══════════════════════════════════════════

@bot.command(name="reiniciar")
@is_admin_channel()
@has_mod_role()
async def reiniciar(ctx, minutos: int = 10):
    """Programa un reinicio manual."""
    if not 1 <= minutos <= 120:
        await ctx.send("❌ El tiempo debe estar entre 1 y 120 minutos.")
        return
    if restart_in_progress:
        await ctx.send("⚠️ Ya hay un reinicio en curso. Usa `!abort_restart` para cancelarlo.")
        return
    ok = schedule_restart(minutos, initiated_by=ctx.author.display_name)
    if ok:
        await ctx.send(f"{EMOJI['warning']} Reinicio programado en **{minutos} min** por {ctx.author.display_name}.")
    else:
        await ctx.send("❌ No se pudo programar el reinicio.")


@bot.command(name="abort_restart")
@is_admin_channel()
@has_mod_role()
async def abort_restart_cmd(ctx):
    """Cancela el reinicio en curso."""
    if abort_restart():
        await ctx.send(f"✅ Reinicio cancelado por {ctx.author.display_name}.")
        send_webhook(
            title="🚫 Reinicio cancelado",
            description=f"El reinicio ha sido cancelado por **{ctx.author.display_name}**.",
            color=COLOR["info"],
            channel="general",
        )
    else:
        await ctx.send("ℹ️ No hay ningún reinicio en curso.")


@bot.command(name="perks")
@is_admin_channel()
@has_mod_role()
async def perks(ctx, *, username: str):
    """Muestra las habilidades de un jugador (del último login)."""
    data = parse_perks(username)
    if not data:
        await ctx.send(f"❌ No se encontraron datos de perks para **{username}**.")
        return
    # Agrupar habilidades por categoría visual
    lines = [f"• **{skill}**: {level}" for skill, level in sorted(data.items())]
    embed = discord.Embed(
        title=f"🎯 Perks de {username}",
        description="\n".join(lines) or "*Sin datos*",
        color=COLOR["info"],
    )
    embed.set_footer(text=f"Datos del último login • Caché {PERK_CACHE_DURATION} min")
    await ctx.send(embed=embed)


@bot.command(name="reset_perk_cache")
@is_admin_channel()
@has_admin_role()
async def reset_perk_cache(ctx):
    """Limpia la caché de perks."""
    global perk_cache, perk_cache_time
    perk_cache = {}
    perk_cache_time = None
    await ctx.send("✅ Caché de perks limpiada.")


@bot.command(name="mods")
@is_admin_channel()
@has_mod_role()
async def list_mods(ctx):
    """Lista los mods activos en el servidor."""
    if not SERVER_INI_PATH:
        await ctx.send("❌ `SERVER_INI_PATH` no configurado en .env")
        return
    workshop_ids, mod_ids = get_mod_ids()
    if not workshop_ids:
        await ctx.send("*No hay mods configurados.*")
        return
    lines = []
    for i, wid in enumerate(workshop_ids):
        mid = mod_ids[i] if i < len(mod_ids) else "?"
        lines.append(f"• Workshop: `{wid}` | Mod ID: `{mid}`")
    embed = discord.Embed(
        title=f"{EMOJI['mod']} Mods del servidor ({len(workshop_ids)})",
        description="\n".join(lines[:20]),
        color=COLOR["mod"],
    )
    await ctx.send(embed=embed)


@bot.command(name="add_mod")
@is_admin_channel()
@has_admin_role()
async def add_mod_cmd(ctx, workshop_id: str, mod_id: str):
    """Añade un mod al servidor. Uso: !add_mod <workshop_id> <mod_id>"""
    if not SERVER_INI_PATH:
        await ctx.send("❌ `SERVER_INI_PATH` no configurado en .env")
        return
    ok = add_mod(workshop_id, mod_id)
    if ok:
        await ctx.send(f"✅ Mod `{workshop_id}` añadido. Reinicia el servidor para aplicarlo.")
        log_ch = bot.get_channel(CHANNEL_LOGS)
        if log_ch:
            await log_ch.send(embed=discord.Embed(
                title=f"{EMOJI['mod']} Mod añadido",
                description=f"Workshop: `{workshop_id}` | Mod ID: `{mod_id}`\nPor: {ctx.author.display_name}",
                color=COLOR["mod"],
            ))
    else:
        await ctx.send(f"⚠️ El mod `{workshop_id}` ya está en la lista.")


@bot.command(name="remove_mod")
@is_admin_channel()
@has_admin_role()
async def remove_mod_cmd(ctx, workshop_id: str):
    """Elimina un mod del servidor. Uso: !remove_mod <workshop_id>"""
    if not SERVER_INI_PATH:
        await ctx.send("❌ `SERVER_INI_PATH` no configurado en .env")
        return
    ok = remove_mod(workshop_id)
    if ok:
        await ctx.send(f"✅ Mod `{workshop_id}` eliminado. Reinicia el servidor para aplicarlo.")
        log_ch = bot.get_channel(CHANNEL_LOGS)
        if log_ch:
            await log_ch.send(embed=discord.Embed(
                title=f"{EMOJI['mod']} Mod eliminado",
                description=f"Workshop: `{workshop_id}`\nPor: {ctx.author.display_name}",
                color=COLOR["error"],
            ))
    else:
        await ctx.send(f"❌ No se encontró el mod `{workshop_id}`.")


@bot.command(name="backup")
@is_admin_channel()
@has_admin_role()
async def backup_cmd(ctx):
    """Crea un backup del servidor."""
    if not BACKUP_SRC_PATH:
        await ctx.send("❌ `BACKUP_SRC_PATH` no configurado en .env")
        return
    await ctx.send(f"{EMOJI['backup']} Creando backup...")
    path = do_backup()
    log_ch = bot.get_channel(CHANNEL_LOGS)
    if path:
        size_mb = os.path.getsize(path) / (1024 * 1024)
        # Contar backups restantes
        existing = [f for f in os.listdir(BACKUP_DST_PATH)
                    if f.startswith("pz_backup_") and f.endswith(".tar.gz")]
        await ctx.send(
            f"✅ Backup creado: `{os.path.basename(path)}` ({size_mb:.1f} MB)\n"
            f"📁 Backups almacenados: {len(existing)} (retención: {BACKUP_RETENTION_DAYS} días)"
        )
        if log_ch:
            await log_ch.send(embed=discord.Embed(
                title=f"{EMOJI['backup']} Backup completado",
                description=(
                    f"`{os.path.basename(path)}` — {size_mb:.1f} MB\n"
                    f"Backups almacenados: {len(existing)}\n"
                    f"Por: {ctx.author.display_name}"
                ),
                color=COLOR["backup"],
            ))
    else:
        await ctx.send(f"{EMOJI['error']} Error al crear el backup.")
        if log_ch:
            await log_ch.send(embed=discord.Embed(
                title=f"{EMOJI['error']} Error en backup",
                description="No se pudo crear el backup.",
                color=COLOR["error"],
            ))


# ── Comandos RCON encapsulados ───────────────────────────────────────────────

@bot.command(name="save")
@is_admin_channel()
@has_mod_role()
async def save(ctx):
    """Guarda el servidor."""
    resp = rcon_command("save")
    await ctx.send(f"💾 `{resp}`")

@bot.command(name="kick")
@is_admin_channel()
@has_mod_role()
async def kick(ctx, username: str, *, reason: str = "Sin motivo"):
    """Expulsa a un jugador. Uso: !kick <usuario> [motivo]"""
    resp = rcon_command(f'kickuser "{username}" -r "{reason}"')
    await ctx.send(f"👢 `{resp}`")

@bot.command(name="ban")
@is_admin_channel()
@has_admin_role()
async def ban(ctx, username: str, *, reason: str = "Sin motivo"):
    """Banea a un jugador. Uso: !ban <usuario> [motivo]"""
    resp = rcon_command(f'banuser "{username}" -r "{reason}"')
    await ctx.send(f"🔨 `{resp}`")

@bot.command(name="unban")
@is_admin_channel()
@has_admin_role()
async def unban(ctx, username: str):
    """Desbanea a un jugador. Uso: !unban <usuario>"""
    resp = rcon_command(f'unbanuser "{username}"')
    await ctx.send(f"✅ `{resp}`")

@bot.command(name="teleport")
@is_admin_channel()
@has_mod_role()
async def teleport(ctx, player1: str, player2: str):
    """Teleporta player1 a player2. Uso: !teleport <origen> <destino>"""
    resp = rcon_command(f'teleport "{player1}" "{player2}"')
    await ctx.send(f"✈️ `{resp}`")

@bot.command(name="additem")
@is_admin_channel()
@has_admin_role()
async def additem(ctx, username: str, item: str, amount: int = 1):
    """Da un item a un jugador. Uso: !additem <usuario> <item> [cantidad]"""
    resp = rcon_command(f'additem "{username}" "{item}" {amount}')
    await ctx.send(f"📦 `{resp}`")

@bot.command(name="addxp")
@is_admin_channel()
@has_admin_role()
async def addxp(ctx, username: str, perk: str, xp: int):
    """Añade XP a un perk. Uso: !addxp <usuario> <perk> <cantidad>"""
    resp = rcon_command(f'addxp "{username}" {perk}={xp}')
    await ctx.send(f"⭐ `{resp}`")

@bot.command(name="makeadmin")
@is_admin_channel()
@has_admin_role()
async def makeadmin(ctx, username: str):
    """Da permisos de admin a un jugador."""
    resp = rcon_command(f'grantadmin "{username}"')
    await ctx.send(f"👑 `{resp}`")

@bot.command(name="removeadmin")
@is_admin_channel()
@has_admin_role()
async def removeadmin(ctx, username: str):
    """Quita permisos de admin a un jugador."""
    resp = rcon_command(f'removeadmin "{username}"')
    await ctx.send(f"✅ `{resp}`")

@bot.command(name="chopper")
@is_admin_channel()
@has_mod_role()
async def chopper(ctx):
    """Activa el evento del helicóptero."""
    resp = rcon_command("chopper")
    await ctx.send(f"🚁 `{resp}`")

@bot.command(name="rain")
@is_admin_channel()
@has_mod_role()
async def rain(ctx, action: str = "start"):
    """Controla la lluvia. Uso: !rain start|stop"""
    if action not in ("start", "stop"):
        await ctx.send("❌ Usa `start` o `stop`.")
        return
    resp = rcon_command(f"{action}rain")
    await ctx.send(f"🌧️ `{resp}`")

@bot.command(name="broadcast")
@is_admin_channel()
@has_mod_role()
async def broadcast(ctx, *, message: str):
    """Envía un mensaje a todos los jugadores."""
    rcon_broadcast(message)
    await ctx.send(f"📢 Mensaje enviado: *{message}*")

@bot.command(name="rcon")
@is_admin_channel()
@has_admin_role()
async def rcon_cmd(ctx, *, comando: str):
    """Ejecuta un comando RCON directo."""
    resp = rcon_command(comando)
    await ctx.send(f"```\n{resp[:1900]}\n```")



# ═══════════════════════════════════════════
#  COMANDOS — CANAL GENERAL (adicionales)
# ═══════════════════════════════════════════

@bot.command(name="bot_info")
@is_general_channel()
async def bot_info(ctx):
    """Información sobre el bot."""
    embed = discord.Embed(
        title="🤖 PZBot",
        description=f"Bot de gestión para **{SERVER_NAME}**",
        color=COLOR["info"],
    )
    embed.add_field(name="Servidor",  value=f"`{SERVER_ADDRESS}`", inline=True)
    embed.add_field(name="Prefijo",   value=f"`{COMMAND_PREFIX}`", inline=True)
    embed.add_field(name="Canales",   value=f"General / Admin / Logs", inline=True)
    embed.add_field(name="Comandos generales",
                    value="`!status` `!jugadores` `!reinicios` `!game_date` `!bot_info`",
                    inline=False)
    embed.add_field(name="Comandos admin",
                    value="`!reiniciar` `!abort_restart` `!kick` `!ban` `!perks` `!mods` `!backup` y más...",
                    inline=False)
    await ctx.send(embed=embed)


@bot.command(name="game_date")
@is_general_channel()
async def game_date(ctx):
    """Muestra la fecha actual dentro del juego."""
    resp = rcon_command("gettime")
    if resp.startswith("[RCON ERROR]"):
        await ctx.send(f"{EMOJI['offline']} El servidor no responde.")
        return
    embed = discord.Embed(
        title="📅 Fecha en el juego",
        description=f"`{resp}`",
        color=COLOR["info"],
    )
    await ctx.send(embed=embed)


# ═══════════════════════════════════════════
#  COMANDOS — CANAL ADMIN (adicionales)
# ═══════════════════════════════════════════

@bot.command(name="start_server")
@is_admin_channel()
@has_admin_role()
async def start_server(ctx):
    """Arranca el servidor via AMP."""
    await ctx.send(f"{EMOJI['online']} Enviando orden de arranque a AMP...")
    result = amp_start_server()
    if result:
        await ctx.send("✅ Orden enviada. El servidor debería arrancar en breve.")
    else:
        await ctx.send(f"{EMOJI['error']} No se pudo conectar con AMP.")


@bot.command(name="stop_server")
@is_admin_channel()
@has_admin_role()
async def stop_server_cmd(ctx):
    """Guarda y para el servidor via AMP."""
    rcon_command("save")
    await ctx.send(f"{EMOJI['offline']} Guardando y parando el servidor...")
    result = amp_stop_server()
    if result:
        await ctx.send("✅ Orden enviada.")
    else:
        await ctx.send(f"{EMOJI['error']} No se pudo conectar con AMP.")


@bot.command(name="restart_server")
@is_admin_channel()
@has_admin_role()
async def restart_server_cmd(ctx):
    """Reinicia el servidor inmediatamente via AMP."""
    rcon_command("save")
    rcon_broadcast("[AVISO] El servidor se reinicia AHORA por orden del administrador.")
    await ctx.send(f"{EMOJI['restart']} Reiniciando servidor...")
    amp_stop_server()
    import asyncio
    await asyncio.sleep(5)
    amp_start_server()
    await ctx.send("✅ Orden de reinicio enviada.")


@bot.command(name="get_ram_cpu")
@is_admin_channel()
@has_mod_role()
async def get_ram_cpu(ctx):
    """Muestra el uso de RAM y CPU de la máquina."""
    cpu = psutil.cpu_percent(interval=1)
    ram = psutil.virtual_memory()
    disk = psutil.disk_usage('/')
    embed = discord.Embed(
        title=f"{EMOJI['wrench']} Recursos del servidor",
        color=COLOR["info"],
        timestamp=datetime.now(timezone.utc),
    )
    embed.add_field(name="🖥️ CPU",  value=f"{cpu:.1f}%", inline=True)
    embed.add_field(name="🧠 RAM",
                    value=f"{ram.used/1024**3:.1f} / {ram.total/1024**3:.1f} GB ({ram.percent}%)",
                    inline=True)
    embed.add_field(name="💿 Disco",
                    value=f"{disk.used/1024**3:.1f} / {disk.total/1024**3:.1f} GB ({disk.percent}%)",
                    inline=True)
    await ctx.send(embed=embed)


@bot.command(name="get_settings")
@is_admin_channel()
@has_admin_role()
async def get_settings(ctx):
    """Muestra la configuración actual del bot."""
    embed = discord.Embed(title=f"{EMOJI['wrench']} Configuración del bot", color=COLOR["info"])
    embed.add_field(name="Servidor",            value=SERVER_ADDRESS or "?",       inline=True)
    embed.add_field(name="RCON",                value=f"{RCON_HOST}:{RCON_PORT}",  inline=True)
    embed.add_field(name="AMP",                 value=AMP_INSTANCE_URL,            inline=True)
    embed.add_field(name="Log path",            value=f"`{LOG_PATH}`",             inline=False)
    embed.add_field(name="Server INI",          value=f"`{SERVER_INI_PATH or 'no configurado'}`", inline=False)
    embed.add_field(name="Check mods cada",     value=f"{MOD_CHECK_INTERVAL} min", inline=True)
    embed.add_field(name="Reinicio por update", value=f"{MOD_UPDATE_RESTART_DELAY} min", inline=True)
    embed.add_field(name="Caché perks",         value=f"{PERK_CACHE_DURATION} min", inline=True)
    embed.add_field(name="Zona horaria",        value=str(AMP_TZ),                 inline=True)
    await ctx.send(embed=embed)


@bot.command(name="godmode")
@is_admin_channel()
@has_admin_role()
async def godmode(ctx, username: str):
    """Activa/desactiva modo dios para un jugador."""
    resp = rcon_command(f'godmode "{username}"')
    await ctx.send(f"🛡️ `{resp}`")


@bot.command(name="invisible")
@is_admin_channel()
@has_admin_role()
async def invisible(ctx, username: str):
    """Activa/desactiva invisibilidad para un jugador."""
    resp = rcon_command(f'invisible "{username}"')
    await ctx.send(f"👻 `{resp}`")


@bot.command(name="noclip")
@is_admin_channel()
@has_admin_role()
async def noclip(ctx, username: str):
    """Activa/desactiva noclip para un jugador."""
    resp = rcon_command(f'noclip "{username}"')
    await ctx.send(f"🌫️ `{resp}`")


@bot.command(name="add_user")
@is_admin_channel()
@has_admin_role()
async def add_user(ctx, username: str, password: str):
    """Añade un usuario a la whitelist con contraseña. Uso: !add_user <usuario> <password>"""
    resp = rcon_command(f'adduser "{username}" "{password}"')
    await ctx.send(f"👤 `{resp}`")


@bot.command(name="add_to_whitelist")
@is_admin_channel()
@has_admin_role()
async def add_to_whitelist(ctx, username: str):
    """Añade un usuario conectado a la whitelist."""
    resp = rcon_command(f'addusertowhitelist "{username}"')
    await ctx.send(f"✅ `{resp}`")


@bot.command(name="remove_from_whitelist")
@is_admin_channel()
@has_admin_role()
async def remove_from_whitelist(ctx, username: str):
    """Elimina un usuario de la whitelist."""
    resp = rcon_command(f'removeuserfromwhitelist "{username}"')
    await ctx.send(f"✅ `{resp}`")


@bot.command(name="ban_steamid")
@is_admin_channel()
@has_admin_role()
async def ban_steamid(ctx, steam_id: str):
    """Banea un Steam ID. Uso: !ban_steamid <steamid>"""
    resp = rcon_command(f'banid {steam_id}')
    await ctx.send(f"🔨 `{resp}`")


@bot.command(name="unban_steamid")
@is_admin_channel()
@has_admin_role()
async def unban_steamid(ctx, steam_id: str):
    """Desbanea un Steam ID. Uso: !unban_steamid <steamid>"""
    resp = rcon_command(f'unbanid {steam_id}')
    await ctx.send(f"✅ `{resp}`")


@bot.command(name="show_options")
@is_admin_channel()
@has_admin_role()
async def show_options(ctx):
    """Muestra las opciones actuales del servidor en la consola."""
    resp = rcon_command("showoptions")
    # Respuesta puede ser larga, truncar
    if len(resp) > 1800:
        resp = resp[:1800] + "\n...(truncado)"
    await ctx.send("```\n" + resp + "\n```")


@bot.command(name="reload_options")
@is_admin_channel()
@has_admin_role()
async def reload_options(ctx):
    """Recarga las opciones del servidor."""
    resp = rcon_command("reloadoptions")
    await ctx.send(f"🔄 `{resp}`")


@bot.command(name="change_option")
@is_admin_channel()
@has_admin_role()
async def change_option(ctx, option: str, value: str):
    """Cambia una opción del servidor. Uso: !change_option <opcion> <valor>"""
    resp = rcon_command(f'changeoption "{option}" "{value}"')
    await ctx.send(f"⚙️ `{resp}`")
    log_ch = bot.get_channel(CHANNEL_LOGS)
    if log_ch:
        await log_ch.send(embed=discord.Embed(
            title=f"{EMOJI['wrench']} Opción cambiada",
            description=f"`{option}` → `{value}`\nPor: {ctx.author.display_name}",
            color=COLOR["warning"],
        ))


@bot.command(name="set_mod_check_interval")
@is_admin_channel()
@has_admin_role()
async def set_mod_check_interval(ctx, minutes: int):
    """Cambia el intervalo de comprobación de mods (en minutos)."""
    global MOD_CHECK_INTERVAL
    if not 5 <= minutes <= 1440:
        await ctx.send("❌ El intervalo debe estar entre 5 y 1440 minutos.")
        return
    MOD_CHECK_INTERVAL = minutes
    check_mods_task.change_interval(minutes=minutes)
    await ctx.send(f"✅ Intervalo de comprobación de mods: **{minutes} min**")


@bot.command(name="set_mod_restart_delay")
@is_admin_channel()
@has_admin_role()
async def set_mod_restart_delay(ctx, minutes: int):
    """Cambia el tiempo de aviso antes del reinicio por update de mods."""
    global MOD_UPDATE_RESTART_DELAY
    if not 1 <= minutes <= 60:
        await ctx.send("❌ El tiempo debe estar entre 1 y 60 minutos.")
        return
    MOD_UPDATE_RESTART_DELAY = minutes
    await ctx.send(f"✅ Reinicio por update de mods: **{minutes} min**")


@bot.command(name="set_perk_cache")
@is_admin_channel()
@has_admin_role()
async def set_perk_cache(ctx, minutes: int):
    """Cambia la duración de la caché de perks (en minutos)."""
    global PERK_CACHE_DURATION
    if not 1 <= minutes <= 1440:
        await ctx.send("❌ La duración debe estar entre 1 y 1440 minutos.")
        return
    PERK_CACHE_DURATION = minutes
    await ctx.send(f"✅ Caché de perks: **{minutes} min**")


# ── Manejo de errores ────────────────────────────────────────────────────────
@bot.event
async def on_command_error(ctx, error):
    if isinstance(error, commands.CheckFailure):
        await ctx.message.delete(delay=2)
    elif isinstance(error, commands.MissingRequiredArgument):
        await ctx.send(f"❌ Faltan argumentos. Usa `{COMMAND_PREFIX}help {ctx.command}`")
    elif isinstance(error, commands.BadArgument):
        await ctx.send("❌ Argumento inválido.")
    elif isinstance(error, commands.CommandNotFound):
        pass


# ─────────────────────────────────────────
#  Main
# ─────────────────────────────────────────
if __name__ == "__main__":
    if AMP_USER and AMP_PASSWORD:
        amp_login()
        events = amp_get_schedule()
        stops  = [e for e in events if e["action"] in ("stop", "restart")]
        starts = [e for e in events if e["action"] == "start"]
        if stops:
            next_restart_time = stops[0]["next_run"]
            print(f"[AMP] Próximo stop/reinicio: {next_restart_time} ({stops[0]['description']})")
        if starts:
            next_start_time = starts[0]["next_run"]
            print(f"[AMP] Próximo start: {next_start_time} ({starts[0]['description']})")
    else:
        print("[AMP] Sin credenciales — horarios no disponibles.")

    # Inicializar caché de mods al arrancar
    if SERVER_INI_PATH:
        workshop_ids, _ = get_mod_ids()
        if workshop_ids:
            mod_version_cache.update(get_steam_mod_updates(workshop_ids))
            print(f"[MODS] Caché inicializada con {len(mod_version_cache)} mods.")

    threading.Thread(target=watch_logs, daemon=True).start()

    if DISCORD_TOKEN:
        print("[BOT] Iniciando...")
        bot.run(DISCORD_TOKEN)
    else:
        print("[BOT] Sin DISCORD_TOKEN — solo modo webhook.")
        while True:
            time.sleep(60)
