# PZBot — Project Zomboid Discord Bot

Bot de gestión para servidores dedicados de **Project Zomboid**, escrito en Python. Envía notificaciones automáticas a Discord, permite administrar el servidor desde canales de texto y se integra con **AMP (CubeCoders)** para leer horarios de reinicio y gestionar el ciclo de vida del servidor.

> Inspirado en [PZServerDiscordBot](https://github.com/egebilecen/PZServerDiscordBot) de egebilecen, reescrito en Python para servidores Linux.

---

## Características

- **Notificaciones automáticas** — arranque, apagado, jugadores conectados/desconectados y avisos de reinicio en el juego y en Discord.
- **Integración con AMP** — lee los horarios de reinicio configurados en AMP y los muestra en `!status`. Detecta si el servidor cae en horario activo y lo relanza automáticamente.
- **Detector de actualizaciones de mods** — consulta Steam Workshop periódicamente y avisa (y reinicia) cuando hay actualizaciones disponibles.
- **Perk Parser** — lee los logs de PZ para consultar las habilidades de cualquier jugador en su último login.
- **Gestión de mods desde Discord** — añade o elimina mods del `servertest.ini` sin tocar el servidor manualmente.
- **Backups automáticos** — comprime el directorio de saves en `.tar.gz` con retención configurable (por defecto 7 días).
- **Tres canales separados** — general (usuarios), admin (moderadores/admins) y logs (notificaciones automáticas).
- **45 comandos** organizados por permisos.

---

## Sistemas operativos compatibles

| SO | Compatibilidad |
|---|---|
| Linux (Ubuntu 22.04 / 24.04) | ✅ Probado |
| Linux (Debian, otras distros) | ✅ Compatible |
| Windows | ⚠️ No probado (debería funcionar con Python 3.12+) |
| macOS | ⚠️ No probado |

> El bot está diseñado para correr en el **mismo servidor** que la instancia de PZ gestionada por AMP.

---

## Requisitos

- Python 3.12 o superior
- AMP (CubeCoders) con la instancia de PZ en HTTP (puerto configurable, típicamente 8085)
- RCON habilitado en el `servertest.ini`
- Un bot de Discord con `Message Content Intent` activado

### Dependencias Python

```bash
pip3 install discord.py mcrcon requests python-dotenv pytz psutil --break-system-packages
```

---

## Instalación

### 1. Crear el bot de Discord

1. Ve a [Discord Developer Portal](https://discord.com/developers/applications) y crea una nueva aplicación.
2. En **Bot** → activa `Message Content Intent`.
3. Copia el **Token** del bot.
4. En **OAuth2 → URL Generator**, selecciona `bot` y los permisos: `Send Messages`, `Embed Links`, `Read Message History`, `Manage Messages`.
5. Usa la URL generada para invitar el bot a tu servidor.

### 2. Crear usuario en AMP para el bot

En el panel de AMP ve a **Configuration → User Management → Add User** y crea un usuario (por ejemplo `PZBOT`) **sin 2FA**. Asígnale permisos mínimos sobre la instancia PZ:
- `Core.Login`
- `Core.GetScheduleData`
- `Core.GetStatus`
- `Core.Start` / `Core.Stop` (si quieres que el bot pueda arrancar/parar el servidor)

### 3. Configurar RCON en el servidor PZ

En el `servertest.ini` del servidor asegúrate de tener:

```ini
RCONPort=27015
RCONPassword=tu_password_rcon
```

Reinicia el servidor para aplicar los cambios.

### 4. Instalar el bot

```bash
# Crear directorio
sudo mkdir /opt/pzbot

# Instalar dependencias
pip3 install discord.py mcrcon requests python-dotenv pytz psutil --break-system-packages

# Copiar archivos
sudo cp pzbot.py /opt/pzbot/
sudo cp .env.example /opt/pzbot/.env

# Editar configuración
sudo nano /opt/pzbot/.env
```

### 5. Instalar como servicio systemd

```bash
sudo cp pzbot.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable pzbot
sudo systemctl start pzbot

# Verificar que funciona
sudo journalctl -u pzbot -f
```

---

## Configuración (.env)

Copia `.env.example` como `.env` y rellena los valores:

```env
# ── Discord ───────────────────────────────
DISCORD_TOKEN=token_del_bot

# IDs de los tres canales (clic derecho → Copiar ID en Discord con Modo Desarrollador)
CHANNEL_GENERAL=ID_CANAL_GENERAL
CHANNEL_ADMIN=ID_CANAL_ADMIN
CHANNEL_LOGS=ID_CANAL_LOGS

# ── RCON ──────────────────────────────────
RCON_HOST=127.0.0.1
RCON_PORT=27015
RCON_PASSWORD=password_rcon

# ── AMP ───────────────────────────────────
AMP_INSTANCE_URL=http://localhost:8085
AMP_USER=usuario_bot_amp
AMP_PASSWORD=password_amp
AMP_TIMEZONE=Europe/Madrid

# ── Servidor ──────────────────────────────
LOG_PATH=/ruta/a/Zomboid/Logs
SERVER_NAME=Mi Servidor PZ
SERVER_ADDRESS=mi-servidor.ddns.net:16261
COMMAND_PREFIX=!
SERVER_INI_PATH=/ruta/a/Zomboid/Server/servertest.ini

# ── Backups ───────────────────────────────
BACKUP_SRC_PATH=/ruta/a/Zomboid/Saves
BACKUP_DST_PATH=/ruta/a/backups/pz
BACKUP_RETENTION_DAYS=7

# ── Mods ──────────────────────────────────
MOD_CHECK_INTERVAL=30
MOD_UPDATE_RESTART_DELAY=10

# ── Perks ─────────────────────────────────
PERK_CACHE_DURATION=30
```

> Para obtener el ID de un canal: activa el **Modo Desarrollador** en Discord (Ajustes → Avanzado), luego clic derecho sobre el canal → **Copiar ID del canal**.

> La ruta de AMP en Linux suele ser: `/home/amp/.ampdata/instances/NOMBRE_INSTANCIA/project-zomboid/STEAM_ID/Zomboid/`

---

## Comandos

### 🌐 Canal General — todos los usuarios

| Comando | Descripción |
|---|---|
| `!status` | Estado del servidor, jugadores conectados, uptime y próximo reinicio |
| `!jugadores` | Lista de jugadores conectados |
| `!reinicios` | Horario completo del servidor según AMP |
| `!game_date` | Fecha actual dentro del juego |
| `!bot_info` | Información sobre el bot y comandos disponibles |

### 🔧 Canal Admin — roles Admin y Moderator

| Comando | Descripción |
|---|---|
| `!reiniciar [min]` | Programa un reinicio con avisos progresivos (por defecto 10 min) |
| `!abort_restart` | Cancela el reinicio en curso |
| `!broadcast <mensaje>` | Envía un mensaje a todos los jugadores |
| `!kick <usuario> [motivo]` | Expulsa a un jugador |
| `!teleport <origen> <destino>` | Teleporta un jugador a otro |
| `!chopper` | Activa el evento del helicóptero |
| `!rain start\|stop` | Inicia o para la lluvia |
| `!save` | Guarda el mundo |
| `!perks <usuario>` | Muestra las habilidades del jugador en su último login |
| `!reset_perk_cache` | Limpia la caché de perks |
| `!mods` | Lista los mods activos en el servidor |
| `!get_ram_cpu` | Uso de CPU, RAM y disco de la máquina |
| `!get_settings` | Configuración actual del bot |
| `!start_server` | Arranca el servidor via AMP |
| `!stop_server` | Para el servidor via AMP |
| `!restart_server` | Reinicia el servidor inmediatamente via AMP |
| `!set_mod_check_interval <min>` | Cambia el intervalo de comprobación de updates de mods |
| `!set_mod_restart_delay <min>` | Cambia el tiempo de aviso antes del reinicio por update |
| `!set_perk_cache <min>` | Cambia la duración de la caché de perks |

### 🔒 Canal Admin — solo rol Admin

| Comando | Descripción |
|---|---|
| `!rcon <comando>` | Ejecuta un comando RCON directo en el servidor |
| `!add_mod <workshop_id> <mod_id>` | Añade un mod al servidor (edita el servertest.ini) |
| `!remove_mod <workshop_id>` | Elimina un mod del servidor |
| `!backup` | Crea un backup comprimido (.tar.gz) del servidor |
| `!ban <usuario> [motivo]` | Banea a un jugador |
| `!unban <usuario>` | Desbanea a un jugador |
| `!ban_steamid <steamid>` | Banea por Steam ID |
| `!unban_steamid <steamid>` | Desbanea por Steam ID |
| `!makeadmin <usuario>` | Da permisos de admin en el juego |
| `!removeadmin <usuario>` | Quita permisos de admin en el juego |
| `!godmode <usuario>` | Activa/desactiva modo dios |
| `!invisible <usuario>` | Activa/desactiva invisibilidad para zombis |
| `!noclip <usuario>` | Activa/desactiva atravesar objetos sólidos |
| `!add_user <usuario> <password>` | Añade un usuario a la whitelist con contraseña |
| `!add_to_whitelist <usuario>` | Añade un usuario conectado a la whitelist |
| `!remove_from_whitelist <usuario>` | Elimina un usuario de la whitelist |
| `!additem <usuario> <item> [cantidad]` | Da un item a un jugador |
| `!addxp <usuario> <perk> <xp>` | Añade XP a un perk |
| `!show_options` | Muestra las opciones actuales del servidor |
| `!reload_options` | Recarga las opciones del servidor |
| `!change_option <opcion> <valor>` | Cambia una opción del servidor en caliente |

### 📋 Canal Logs — solo notificaciones automáticas

| Notificación | Cuándo se envía |
|---|---|
| 🟢 Servidor Online | Al detectar arranque en los logs |
| 🔴 Servidor Offline | Al detectar apagado en los logs |
| 📥 Jugador conectado | Al entrar un jugador |
| 📤 Jugador desconectado | Al salir un jugador |
| 🔄 Reinicio programado | Al iniciar un reinicio con avisos |
| ⚠️ Aviso de reinicio | A los 60, 30, 15, 5 y 1 min antes del reinicio |
| 🧩 Mod actualizado | Cuando Steam Workshop detecta una actualización |
| 💾 Backup completado | Tras ejecutar `!backup` |
| 🥾 Auto-start activado | Cuando el servidor cae en horario activo |
| ❌ Error de auto-start | Si AMP no responde al intentar arrancar |

---

## Estructura de archivos

```
/opt/pzbot/
├── pzbot.py          # Bot principal
├── .env              # Configuración (no subir a git)
└── pzbot.service     # Servicio systemd
```

---

## Roles de Discord requeridos

El bot usa los siguientes nombres de roles (sensible a mayúsculas/minúsculas):

- `Admin` o `admin` → acceso completo a todos los comandos
- `Moderator` o `moderator` → acceso a comandos de gestión (kick, reiniciar, perks...)

---

## Licencia

MIT
