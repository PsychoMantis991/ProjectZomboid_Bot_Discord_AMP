# PZBot — Project Zomboid Discord Bot

Bot de gestión para servidores dedicados de **Project Zomboid**, escrito en Python. Envía notificaciones automáticas a Discord, permite administrar el servidor desde canales de texto y se integra con **AMP (CubeCoders)** para leer horarios de reinicio y gestionar el ciclo de vida del servidor.

> Inspirado en [PZServerDiscordBot](https://github.com/egebilecen/PZServerDiscordBot) de egebilecen, reescrito en Python para servidores Linux con soporte nativo para B42.

---

## Características

- **Notificaciones automáticas** — arranque, apagado, jugadores conectados/desconectados, avisos de reinicio en el juego y en Discord.
- **Avisos automáticos de reinicio** — monitoriza los horarios de AMP y envía avisos a 60, 30, 15, 5 y 1 minuto tanto en Discord como en el juego via RCON.
- **Integración con AMP** — lee los horarios configurados en AMP y los muestra en `!status`. Soporta triggers con `except [día]` y zona horaria local.
- **Detector de actualizaciones de mods** — consulta Steam Workshop periódicamente y avisa (y reinicia) cuando hay actualizaciones disponibles.
- **Perk Parser** — lee los logs de PZ para consultar las habilidades de cualquier jugador en su último login.
- **Gestión de mods desde Discord** — añade o elimina mods del `servertest.ini` sin tocar el servidor manualmente.
- **Backups automáticos** — comprime el directorio de saves en `.tar.gz` con retención configurable (por defecto 7 días).
- **Kick y ban interactivos** — menús desplegables con jugadores conectados e historial, modales para motivo e IP.
- **Unban interactivo** — lee el historial completo de `admin.txt` para mostrar la lista de baneados activos.
- **Sin webhook** — todas las notificaciones van directamente a los canales configurados via el bot.
- **Tres canales separados** — general (usuarios), admin (moderadores/admins) y logs (notificaciones automáticas).
- **55 comandos** verificados contra el RCON de B42.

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
- AMP (CubeCoders) con la instancia de PZ (puerto HTTP interno configurable, típicamente 8085)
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

Copia `.env.example` como `.env` y rellena los valores.

| Variable | Descripción |
|---|---|
| `DISCORD_TOKEN` | Token del bot de Discord |
| `CHANNEL_GENERAL` | ID canal general (comandos públicos) |
| `CHANNEL_ADMIN` | ID canal admin (comandos de gestión) |
| `CHANNEL_LOGS` | ID canal logs (notificaciones automáticas) |
| `RCON_HOST` | IP del servidor RCON (normalmente 127.0.0.1) |
| `RCON_PORT` | Puerto RCON (por defecto 27015) |
| `RCON_PASSWORD` | Contraseña RCON del servertest.ini |
| `AMP_INSTANCE_URL` | URL directa a la instancia PZ (ej: http://localhost:8085) |
| `AMP_USER` | Usuario AMP del bot (sin 2FA) |
| `AMP_PASSWORD` | Contraseña del usuario AMP |
| `AMP_TIMEZONE` | Zona horaria del servidor (ej: Europe/Madrid) |
| `LOG_PATH` | Ruta a la carpeta de logs de PZ |
| `SERVER_NAME` | Nombre visible en los mensajes de Discord |
| `SERVER_ADDRESS` | IP:Puerto del servidor (solo informativo) |
| `COMMAND_PREFIX` | Prefijo de comandos (por defecto !) |
| `SERVER_INI_PATH` | Ruta al servertest.ini (para gestión de mods) |
| `BACKUP_SRC_PATH` | Carpeta a comprimir en los backups |
| `BACKUP_DST_PATH` | Carpeta donde guardar los backups |
| `BACKUP_RETENTION_DAYS` | Días de retención de backups (por defecto 7) |
| `MOD_CHECK_INTERVAL` | Minutos entre comprobaciones de mods (por defecto 30) |
| `MOD_UPDATE_RESTART_DELAY` | Minutos de aviso antes del reinicio por update (por defecto 30) |
| `PERK_CACHE_DURATION` | Minutos de caché de perks (por defecto 30) |
| `ADMIN_ROLES` | Roles con acceso total (separados por coma) |
| `MOD_ROLES` | Roles con acceso a gestión (separados por coma) |

> Para obtener el ID de un canal: activa el **Modo Desarrollador** en Discord (Ajustes → Avanzado), clic derecho sobre el canal → **Copiar ID del canal**.

> La ruta de logs en AMP suele ser: `/home/amp/.ampdata/instances/INSTANCIA/project-zomboid/STEAMID/Zomboid/Logs`

> Para encontrar el puerto HTTP interno de la instancia PZ: llama a `GET /API/ADSModule/GetInstances` en la API de AMP y busca el campo `Port` de tu instancia.

---

## Comandos

### 🌐 Canal General — todos los usuarios

| Comando | Descripción |
|---|---|
| `!status` | Estado del servidor, jugadores, uptime y próximo reinicio/inicio |
| `!jugadores` | Lista de jugadores conectados |
| `!reinicios` | Horario completo del servidor según AMP |
| `!bot_info` | Información sobre el bot y comandos disponibles |

### 🔧 Canal Admin — roles Admin y Moderator

| Comando | Descripción |
|---|---|
| `!reiniciar [min]` | Programa un reinicio con avisos progresivos (por defecto 10 min) |
| `!abort_restart` | Cancela el reinicio en curso |
| `!broadcast <mensaje>` | Envía un mensaje a todos los jugadores |
| `!kick` | Expulsa a un jugador (menú interactivo + modal de motivo) |
| `!teleport <origen> <destino>` | Teleporta un jugador a otro |
| `!chopper` | Activa el evento del helicóptero |
| `!gunshot` | Sonido de disparo en jugador aleatorio |
| `!lightning <usuario>` | Lanza un rayo sobre un jugador |
| `!rain start\|stop` | Inicia o para la lluvia |
| `!alarm` | Activa alarma en la posición del admin |
| `!save` | Guarda el mundo |
| `!list` | Lista jugadores conectados via RCON |
| `!createhorde <cantidad> <usuario>` | Crea una horda cerca de un jugador |
| `!addtosafehouse <titulo> <usuario>` | Añade un jugador a una casa segura |
| `!perks <usuario>` | Habilidades del jugador en su último login |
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
| `!ban` | Banea a un jugador (menú interactivo + modal de motivo e IP) |
| `!unban` | Desbanea a un jugador (lista de baneados activos) |
| `!ban_steamid <steamid>` | Banea por Steam ID |
| `!unban_steamid <steamid>` | Desbanea por Steam ID |
| `!addsteamid <steamid>` | Añade un SteamID a la lista de permitidos |
| `!removesteamid <steamid>` | Elimina un SteamID de la lista de permitidos |
| `!add_mod <workshop_id> <mod_id>` | Añade un mod al servidor |
| `!remove_mod <workshop_id>` | Elimina un mod del servidor |
| `!backup` | Crea un backup comprimido (.tar.gz) con retención automática |
| `!godmode <usuario>` | Activa modo dios |
| `!ungodmode <usuario>` | Desactiva modo dios |
| `!invisible <usuario>` | Activa invisibilidad para zombis |
| `!uninvisible <usuario>` | Desactiva invisibilidad |
| `!noclip <usuario>` | Activa atravesar objetos sólidos |
| `!unnoclip <usuario>` | Desactiva noclip |
| `!add_user <usuario> <password>` | Añade un usuario a la whitelist con contraseña |
| `!remove_from_whitelist <usuario>` | Elimina un usuario de la whitelist |
| `!additem <usuario> <item> [cantidad]` | Da un item a un jugador |
| `!addxp <usuario> <perk> <xp>` | Añade XP a un perk |
| `!addkey <usuario> <keyId> [nombre]` | Da una llave a un jugador |
| `!addvehicle <usuario> <Base.Vehiculo>` | Spawna un vehículo para un jugador |
| `!removezombies` | Elimina todos los zombis del servidor |
| `!reload_options` | Recarga las opciones del servidor |
| `!change_option <opcion> <valor>` | Cambia una opción del servidor en caliente |
| `!reloadalllua` | Recarga todos los scripts Lua del servidor |

### 📋 Canal Logs — solo notificaciones automáticas

| Notificación | Cuándo se envía |
|---|---|
| 🟢 Servidor Online | Al detectar arranque en los logs |
| 🔴 Servidor Offline | Al detectar apagado en los logs |
| 📥 Jugador conectado | Al entrar un jugador (connections.txt B42) |
| 📤 Jugador desconectado | Al salir un jugador |
| 🔄 Reinicio programado | Al usar `!reiniciar` |
| ⚠️ Avisos de reinicio | Automáticos a 60, 30, 15, 5 y 1 min (AMP y `!reiniciar`) |
| 🚫 Reinicio cancelado | Al usar `!abort_restart` |
| 🧩 Mod actualizado | Cuando Steam Workshop detecta una actualización |
| 💾 Backup completado | Tras usar `!backup` |
| 👢 Jugador expulsado | Tras usar `!kick` |
| 🔨 Jugador baneado | Tras usar `!ban` |
| ✅ Jugador desbaneado | Tras usar `!unban` |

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

Los nombres de roles se configuran en el `.env` (variables `ADMIN_ROLES` y `MOD_ROLES`). Por defecto:

- `Admin`, `admin`, `Administrador` → acceso completo
- `Moderator`, `moderator` → acceso a comandos de gestión

Cualquier usuario con acceso al **canal admin** puede ejecutar comandos sin verificación de roles adicional, ya que se asume que el control de acceso al canal lo gestiona Discord directamente.

---

## Notas sobre B42

- Las conexiones/desconexiones se leen del archivo `connections.txt` (formato específico de B42).
- Los bans activos se calculan leyendo el historial completo de archivos `admin.txt` de todos los días.
- Los avisos de reinicio automáticos funcionan monitorizando los horarios de AMP cada minuto.
- Comandos no disponibles en B42 via RCON: `grantadmin`, `removeadmin`, `showoptions`, `addusertowhitelist`.

---

## Licencia

MIT
