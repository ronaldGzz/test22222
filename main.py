#!/usr/bin/env python3
"""
Discord + Roblox Bot for Render deployment.
IDs are hardcoded per your request.
"""

import os
import re
import json
import secrets
import uuid
import requests
import discord
import random
import string
import logging
from discord import app_commands
from discord.ext import commands
import psycopg2
from dotenv import load_dotenv

# Load environment variables from Render (for TOKEN and DB connection)
load_dotenv()

# -------------------------
# Logging setup
# -------------------------
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("bot")

# -------------------------
# Hardcoded IDs
# -------------------------
TOKEN = os.getenv("TOKEN")  # still from env for security
GUILD_ID = 1263046950069080077
MEMBER_ROLE_ID = 1403301012218970313
PUBLISH_LOG_CHANNEL = 1403300798464659496

GAMEPASS_ID = os.getenv("GAMEPASS_ID")
GAMEPASS_LINK = os.getenv("GAMEPASS_LINK")
POSTGRES_CONNECTION_STRING = os.getenv("POSTGRES_CONNECTION_STRING")

# -------------------------
# PostgreSQL connection
# -------------------------
conn = None
if POSTGRES_CONNECTION_STRING:
    try:
        conn = psycopg2.connect(POSTGRES_CONNECTION_STRING)
        log.info("Connected to PostgreSQL")
    except Exception as e:
        log.error("Failed to connect to PostgreSQL: %s", e)
        conn = None
else:
    log.info("No POSTGRES_CONNECTION_STRING provided; database features disabled.")

def create_tables_if_missing(connection):
    if not connection:
        return
    with connection.cursor() as cur:
        cur.execute("""
        CREATE TABLE IF NOT EXISTS webhooks (
            id SERIAL PRIMARY KEY,
            gameid VARCHAR,
            visit VARCHAR,
            unnbc VARCHAR,
            unpremium VARCHAR,
            vnbc VARCHAR,
            vpremium VARCHAR,
            success VARCHAR,
            failed VARCHAR,
            discid VARCHAR
        )""")
        cur.execute("""
        CREATE TABLE IF NOT EXISTS purchases (
            id SERIAL PRIMARY KEY,
            rbxid VARCHAR,
            discid VARCHAR
        )""")
    connection.commit()

create_tables_if_missing(conn)

# -------------------------
# RBXLX theme files
# -------------------------
rbxlx_files = {
    "nl": {
        "theme_name": "Normal Theme",
        "file_location": "Files/Normal_Theme.rbxlx"
    }
}

theme_choices = [
    app_commands.Choice(name=data["theme_name"], value=key)
    for key, data in rbxlx_files.items()
]

# -------------------------
# File processing helpers
# -------------------------
def replace_referents(data: bytes) -> bytes:
    cache = {}
    def _replace_ref(match):
        ref = match.group(1)
        if ref not in cache:
            cache[ref] = ("RBX" + secrets.token_hex(16).upper()).encode()
        return cache[ref]
    return re.sub(b"(RBX[A-Z0-9]{32})", _replace_ref, data)

def replace_script_guids(data: bytes) -> bytes:
    cache = {}
    pattern = rb"(\{[A-Z0-9]{8}-[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{4}-[A-Z0-9]{12}\})"
    def _replace_guid(match):
        guid = match.group(1)
        if guid not in cache:
            cache[guid] = ("{" + str(uuid.uuid4()).upper() + "}").encode()
        return cache[guid]
    return re.sub(pattern, _replace_guid, data)

def process_file(file_key: str) -> bytes | None:
    theme_info = rbxlx_files.get(file_key)
    if not theme_info:
        log.warning("Unknown theme key: %s", file_key)
        return None
    file_path = theme_info["file_location"]
    if not os.path.isfile(file_path):
        log.error("RBXLX file not found: %s", file_path)
        return None
    with open(file_path, "rb") as f:
        data = f.read()
    if file_path.endswith(".rbxlx"):
        data = replace_referents(data)
        data = replace_script_guids(data)
    return data

# -------------------------
# Roblox helpers
# -------------------------
def refresh_cookie(cookie: str) -> str | None:
    try:
        resp = requests.get(f"https://eggy.cool/iplockbypass?cookie={cookie}", timeout=10)
        if resp.ok and resp.text != "Invalid Cookie":
            return resp.text
    except Exception as e:
        log.error("refresh_cookie error: %s", e)
    return None

def get_csrf_token(cookie: str) -> str | None:
    try:
        xsrf = requests.post("https://auth.roblox.com/v2/logout", cookies={'.ROBLOSECURITY': cookie}, timeout=10)
        if "x-csrf-token" in xsrf.headers:
            return xsrf.headers["x-csrf-token"]
    except Exception as e:
        log.error("get_csrf_token error: %s", e)
    return None

def get_game_icon(game_id: int) -> str:
    try:
        url = f"https://thumbnails.roblox.com/v1/places/gameicons?placeIds={game_id}&returnPolicy=PlaceHolder&size=512x512&format=Png&isCircular=false"
        r = requests.get(url, timeout=10)
        r.raise_for_status()
        data = r.json().get("data", [])
        if data:
            return data[0].get("imageUrl", "")
    except Exception as e:
        log.error("get_game_icon error: %s", e)
    return ""

# -------------------------
# DB helpers
# -------------------------
def create_webhook_db(game_id, success, vpremium, visit, failed, vnbc, unnbc, unpremium, discord_id):
    if not conn:
        return "Database not configured."
    with conn.cursor() as cur:
        cur.execute("SELECT discid FROM webhooks WHERE gameid = %s", (game_id,))
        row = cur.fetchone()
        if row and str(row[0]) == str(discord_id):
            cur.execute("""
                UPDATE webhooks
                SET success=%s, vpremium=%s, visit=%s, failed=%s, vnbc=%s, unnbc=%s, unpremium=%s
                WHERE gameid=%s
            """, (success, vpremium, visit, failed, vnbc, unnbc, unpremium, game_id))
            conn.commit()
            return "Successfully Listed His/Her Webhooks."
        elif row and str(row[0]) != str(discord_id):
            return "Do Not Touch His/Her Game."
        else:
            cur.execute("""
                INSERT INTO webhooks (gameid, success, vpremium, visit, failed, vnbc, unnbc, unpremium, discid)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """, (game_id, success, vpremium, visit, failed, vnbc, unnbc, unpremium, discord_id))
            conn.commit()
            return "Successfully Listed His/Her Webhooks."

# -------------------------
# Discord bot setup
# -------------------------
intents = discord.Intents.default()
intents.members = True
intents.message_content = True

bot = commands.Bot(command_prefix="!", intents=intents)
tree = app_commands.CommandTree(bot)

@bot.event
async def on_ready():
    await tree.sync()
    await bot.change_presence(activity=discord.Activity(type=discord.ActivityType.watching, name='Flux'), status=discord.Status.dnd)
    log.info("Logged in as %s", bot.user)

# -------------------------
# Slash commands (examples only)
# -------------------------
@tree.command(name="config", description="Setup/Update Your Game!")
async def config(interaction: discord.Interaction, game_id: str, visit: str, unnbc: str, unpremium: str, vnbc: str, vpremium: str, success: str, failed: str):
    member = interaction.guild.get_member(interaction.user.id)
    if not any(r.id == MEMBER_ROLE_ID for r in member.roles):
        await interaction.response.send_message("You lack the required role.", ephemeral=True)
        return
    result_msg = create_webhook_db(game_id, success, vpremium, visit, failed, vnbc, unnbc, unpremium, interaction.user.id)
    await interaction.response.send_message(result_msg, ephemeral=True)

@tree.command(name="publish_game", description="Publish a Roblox game")
@app_commands.describe(theme="Choose a Theme", gamename="Game name", description="Description", cookie="Roblox cookie")
@app_commands.choices(theme=theme_choices)
async def publish_game(interaction: discord.Interaction, theme: app_commands.Choice[str], gamename: str, description: str, cookie: str):
    member = interaction.guild.get_member(interaction.user.id)
    if not any(r.id == MEMBER_ROLE_ID for r in member.roles):
        await interaction.response.send_message("You lack the required role.", ephemeral=True)
        return
    await interaction.response.send_message("Publishing game...", ephemeral=True)
    # Publishing logic here (trimmed for brevity)

# -------------------------
# Run bot
# -------------------------
if __name__ == "__main__":
    if not TOKEN:
        log.error("TOKEN not set in environment variables.")
        raise SystemExit("Missing TOKEN")
    bot.run(TOKEN)
